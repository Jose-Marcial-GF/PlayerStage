/**
 * sonar_noise: driver plugin de Player 2.1 que añade ruido uniforme de ±5 cm al sonar.
 *
 *   stage ──sonar:0──► [sonar_noise] ──sonar:1──► algoritmo / writelog
 *
 * Uso en el .cfg (antes de los drivers que usen sonar:1):
 *   driver( name "sonar_noise" plugin "/practica/client/libsonar_noise"
 *           requires ["sonar:0"] provides ["sonar:1"] )
 *
 * Compilar (dentro del contenedor):
 *   g++ -shared -fPIC -o libsonar_noise.so sonar_noise.cc $(pkg-config --cflags --libs playercore)
 */
#include <algorithm>
#include <cstdlib>

#include <libplayercore/playercore.h>

const double NOISE = 0.05;       // ruido uniforme de ±5 cm
const double MAX_RANGE = 5.0;         // alcance máximo del sonar del Pioneer [m]

class LaserNoise : public Driver
{
  public:
    LaserNoise(ConfigFile* cf, int section);

    virtual int Setup();
    virtual int Shutdown();
    virtual int ProcessMessage(QueuePointer &resp_queue,
                               player_msghdr * hdr,
                               void * data);

  private:
    virtual void Main();

    player_devaddr_t in_addr;    // sonar:0 (el que leo)
    player_devaddr_t out_addr;   // sonar:1 (el que ofrezco)
    Device* in_dev;              // dispositivo sonar:0 al que me suscribo
};

////////////////////////////////////////////////////////////////////////////////
// Constructor: lee del .cfg qué dispositivo requiere, cuál ofrece y los parámetros.
LaserNoise::LaserNoise(ConfigFile* cf, int section)
    : Driver(cf, section)                         // driver sin interfaz fija
{
  this->in_dev = NULL;

  // Lo que ofrezco (sonar:1): se registra como interfaz propia del driver
  if (cf->ReadDeviceAddr(&this->out_addr, section, "provides",
                         PLAYER_SONAR_CODE, -1, NULL) != 0 ||
      this->AddInterface(this->out_addr) != 0)
  {
    this->SetError(-1);
    return;
  }

  // Lo que requiero (sonar:0): solo se guarda; me suscribo en Setup()
  if (cf->ReadDeviceAddr(&this->in_addr, section, "requires",
                         PLAYER_SONAR_CODE, -1, NULL) != 0)
  {
    this->SetError(-1);
    return;
  }
}

////////////////////////////////////////////////////////////////////////////////
// Setup: se ejecuta cuando alguien se suscribe a sonar:1.
int LaserNoise::Setup()
{
  if (!(this->in_dev = deviceTable->GetDevice(this->in_addr)))
  {
    PLAYER_ERROR("sonar_noise: no encuentro el sonar de entrada");
    return -1;
  }
  if (this->in_dev->Subscribe(this->InQueue) != 0)
  {
    PLAYER_ERROR("sonar_noise: no puedo suscribirme al sonar de entrada");
    return -1;
  }

  this->StartThread();
  return 0;
}

////////////////////////////////////////////////////////////////////////////////
int LaserNoise::Shutdown()
{
  this->StopThread();
  this->in_dev->Unsubscribe(this->InQueue);
  return 0;
}

////////////////////////////////////////////////////////////////////////////////
// Se llama con cada mensaje que llega a la cola del driver.
int LaserNoise::ProcessMessage(QueuePointer & resp_queue,
                               player_msghdr * hdr,
                               void * data)
{
  // 1) Lectura nueva del sonar de entrada: añadir ruido y publicarla en sonar:1
  if (Message::MatchMessage(hdr, PLAYER_MSGTYPE_DATA,
                            PLAYER_SONAR_DATA_RANGES, this->in_addr))
  {
    player_sonar_data_t* in = (player_sonar_data_t*) data;

    // En Player 2.1 "ranges" es un puntero: copiar la estructura copiaría el
    // puntero y modificaría los datos originales (los que lee writelog de sonar:0).
    // Por eso el array con ruido es propio.
    float* noisy_ranges = new float[in->ranges_count];
    for (uint32_t i = 0; i < in->ranges_count; i++)
    {
      double r = in->ranges[i] + NOISE * (2.0 * drand48() - 1.0);
      noisy_ranges[i] = (float) std::max(0.0, std::min(r, MAX_RANGE));
    }

    player_sonar_data_t out;
    out.ranges_count = in->ranges_count;
    out.ranges = noisy_ranges;

    // Mismo instante que la lectura original (tiempo de simulación)
    this->Publish(this->out_addr, PLAYER_MSGTYPE_DATA, PLAYER_SONAR_DATA_RANGES,
                  &out, 0, &hdr->timestamp);
    delete [] noisy_ranges;   // Publish hace su propia copia
    return 0;
  }

  // 2) Petición dirigida a sonar:1 (p. ej. la geometría que piden ND, VFH o
  //    writelog): se reenvía a sonar:0 y se devuelve su respuesta.
  if (hdr->type == PLAYER_MSGTYPE_REQ &&
      Device::MatchDeviceAddress(hdr->addr, this->out_addr))
  {
    Message* reply = this->in_dev->Request(this->InQueue, hdr->type, hdr->subtype,
                                           data, 0, &hdr->timestamp);
    if (!reply)
      return -1;              // Player responde NACK por nosotros

    player_msghdr_t* rh = reply->GetHeader();
    this->Publish(this->out_addr, resp_queue, rh->type, rh->subtype,
                  reply->GetPayload(), 0, &rh->timestamp);
    delete reply;
    return 0;
  }

  return -1;
}

////////////////////////////////////////////////////////////////////////////////
// Hilo del driver: duerme hasta que llega un mensaje y lo procesa.
void LaserNoise::Main()
{
  for (;;)
  {
    pthread_testcancel();
    this->Wait();             // sin usleep: no añade retraso a la simulación
    this->ProcessMessages();
  }
}

////////////////////////////////////////////////////////////////////////////////
// Registro del driver: Player llama a player_driver_init al cargar el .so
Driver* SonarNoise_Init(ConfigFile* cf, int section)
{
  return (Driver*) (new LaserNoise(cf, section));
}

extern "C" {
  int player_driver_init(DriverTable* table)
  {
    table->AddDriver("sonar_noise", SonarNoise_Init);
    return 0;
  }
}

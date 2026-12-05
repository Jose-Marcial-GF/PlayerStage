/**
 * laser_noise: driver plugin de Player 2.1 que añade ruido uniforme de ±5 cm al láser.
 *
 *   stage ──laser:0──► [laser_noise] ──laser:1──► algoritmo / writelog
 *
 * Uso en el .cfg (antes de los drivers que usen laser:1):
 *   driver( name "laser_noise" plugin "/practica/client/liblaser_noise"
 *           requires ["laser:0"] provides ["laser:1"] )
 *
 * Compilar (dentro del contenedor):
 *   g++ -shared -fPIC -o liblaser_noise.so laser_noise.cc $(pkg-config --cflags --libs playercore)
 */
#include <algorithm>
#include <cstdlib>

#include <libplayercore/playercore.h>

const double NOISE = 0.05;       // ruido uniforme de ±5 cm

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

    player_devaddr_t in_addr;    // laser:0 (el que leo)
    player_devaddr_t out_addr;   // laser:1 (el que ofrezco)
    Device* in_dev;              // dispositivo laser:0 al que me suscribo
};

////////////////////////////////////////////////////////////////////////////////
// Constructor: lee del .cfg qué dispositivo requiere y cuál ofrece.
LaserNoise::LaserNoise(ConfigFile* cf, int section)
    : Driver(cf, section)                         // driver sin interfaz fija
{
  this->in_dev = NULL;

  // Lo que ofrezco (laser:1): se registra como interfaz propia del driver
  if (cf->ReadDeviceAddr(&this->out_addr, section, "provides",
                         PLAYER_LASER_CODE, -1, NULL) != 0 ||
      this->AddInterface(this->out_addr) != 0)
  {
    this->SetError(-1);
    return;
  }

  // Lo que requiero (laser:0): solo se guarda; me suscribo en Setup()
  if (cf->ReadDeviceAddr(&this->in_addr, section, "requires",
                         PLAYER_LASER_CODE, -1, NULL) != 0)
  {
    this->SetError(-1);
    return;
  }
}

////////////////////////////////////////////////////////////////////////////////
// Setup: se ejecuta cuando alguien se suscribe a laser:1.
int LaserNoise::Setup()
{
  if (!(this->in_dev = deviceTable->GetDevice(this->in_addr)))
  {
    PLAYER_ERROR("laser_noise: no encuentro el láser de entrada");
    return -1;
  }
  if (this->in_dev->Subscribe(this->InQueue) != 0)
  {
    PLAYER_ERROR("laser_noise: no puedo suscribirme al láser de entrada");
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
  // 1) Barrido nuevo del láser de entrada: añadir ruido y publicarlo en laser:1
  if (Message::MatchMessage(hdr, PLAYER_MSGTYPE_DATA,
                            PLAYER_LASER_DATA_SCAN, this->in_addr))
  {
    player_laser_data_t* in = (player_laser_data_t*) data;

    // En Player 2.1 "ranges" es un puntero: copiar la estructura copiaría el
    // puntero y modificaría los datos originales (los que lee writelog de laser:0).
    // Por eso el array con ruido es propio.
    float* noisy_ranges = new float[in->ranges_count];
    for (uint32_t i = 0; i < in->ranges_count; i++)
    {
      double r = in->ranges[i] + NOISE * (2.0 * drand48() - 1.0);
      noisy_ranges[i] = (float) std::max(0.0, std::min(r, (double) in->max_range));
    }

    // Copia de todos los campos (ángulos, resolución, alcance, intensidades, id)
    // y solo se sustituyen las distancias por las que tienen ruido.
    player_laser_data_t out = *in;
    out.ranges = noisy_ranges;

    // Mismo instante que la lectura original (tiempo de simulación)
    this->Publish(this->out_addr, PLAYER_MSGTYPE_DATA, PLAYER_LASER_DATA_SCAN,
                  &out, 0, &hdr->timestamp);
    delete [] noisy_ranges;   // Publish hace su propia copia
    return 0;
  }

  // 2) Petición dirigida a laser:1 (p. ej. la geometría que piden ND, VFH o
  //    writelog): se reenvía a laser:0 y se devuelve su respuesta.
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
Driver* LaserNoise_Init(ConfigFile* cf, int section)
{
  return (Driver*) (new LaserNoise(cf, section));
}

extern "C" {
  int player_driver_init(DriverTable* table)
  {
    table->AddDriver("laser_noise", LaserNoise_Init);
    return 0;
  }
}

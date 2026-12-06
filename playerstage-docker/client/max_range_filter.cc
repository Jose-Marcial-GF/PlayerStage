/**
 * max_range_filter: driver plugin de Player 2.1 para que las lecturas "sin eco" del láser
 * o del sonar no se tomen como obstáculos.
 *
 *   laser:N / sonar:N ──► [max_range_filter] ──► laser:2 / sonar:2 ──► nd
 *
 * Cuando el haz no encuentra nada, Stage devuelve el alcance máximo del sensor (8 m el
 * láser, 5 m el sonar). El ND convierte TODAS las lecturas en puntos de obstáculo, así que
 * esas lecturas forman una pared falsa a 8 m / 5 m alrededor del robot.
 *
 * Una lectura no se puede quitar del barrido (el ND calcula su ángulo por su posición en
 * el array), así que se sustituye por FAR_RANGE: un punto tan lejano que queda fuera de
 * cualquier mapa y no limita ningún hueco.
 *
 * Uso en el .cfg (después del driver de ruido, si lo hay, y antes del nd):
 *   driver( name "max_range_filter" plugin "/practica/client/libmax_range_filter"
 *           requires ["laser:0"] provides ["laser:2"] )
 *   driver( name "max_range_filter" plugin "/practica/client/libmax_range_filter"
 *           requires ["sonar:0"] provides ["sonar:2"] sonar_max_range 5.0 )
 *
 * Compilar (dentro del contenedor):
 *   g++ -shared -fPIC -o libmax_range_filter.so max_range_filter.cc $(pkg-config --cflags --libs playercore)
 */
#include <libplayercore/playercore.h>

const double FAR_RANGE = 1000.0;  // [m] distancia a la que se manda una lectura "sin eco"
const double EPS = 1e-3;          // margen para comparar con el alcance máximo

class MaxRangeFilter : public Driver
{
  public:
    MaxRangeFilter(ConfigFile* cf, int section);

    virtual int Setup();
    virtual int Shutdown();
    virtual int ProcessMessage(QueuePointer &resp_queue,
                               player_msghdr * hdr,
                               void * data);

  private:
    virtual void Main();

    int interf;                  // PLAYER_LASER_CODE o PLAYER_SONAR_CODE
    double sonar_max_range;      // el mensaje del sonar no trae su alcance: se da en el .cfg
    player_devaddr_t in_addr;    // sensor que leo
    player_devaddr_t out_addr;   // sensor filtrado que ofrezco
    Device* in_dev;
};

////////////////////////////////////////////////////////////////////////////////
// Constructor: mira si en el .cfg se le ha dado un láser o un sonar.
MaxRangeFilter::MaxRangeFilter(ConfigFile* cf, int section)
    : Driver(cf, section)
{
  this->in_dev = NULL;
  this->sonar_max_range = cf->ReadLength(section, "sonar_max_range", 5.0);

  if (cf->ReadDeviceAddr(&this->out_addr, section, "provides",
                         PLAYER_LASER_CODE, -1, NULL) == 0)
    this->interf = PLAYER_LASER_CODE;
  else if (cf->ReadDeviceAddr(&this->out_addr, section, "provides",
                              PLAYER_SONAR_CODE, -1, NULL) == 0)
    this->interf = PLAYER_SONAR_CODE;
  else
  {
    PLAYER_ERROR("max_range_filter: provides debe ser un laser o un sonar");
    this->SetError(-1);
    return;
  }

  if (this->AddInterface(this->out_addr) != 0 ||
      cf->ReadDeviceAddr(&this->in_addr, section, "requires",
                         this->interf, -1, NULL) != 0)
  {
    this->SetError(-1);
    return;
  }
}

////////////////////////////////////////////////////////////////////////////////
int MaxRangeFilter::Setup()
{
  if (!(this->in_dev = deviceTable->GetDevice(this->in_addr)))
  {
    PLAYER_ERROR("max_range_filter: no encuentro el sensor de entrada");
    return -1;
  }
  if (this->in_dev->Subscribe(this->InQueue) != 0)
  {
    PLAYER_ERROR("max_range_filter: no puedo suscribirme al sensor de entrada");
    return -1;
  }

  this->StartThread();
  return 0;
}

////////////////////////////////////////////////////////////////////////////////
int MaxRangeFilter::Shutdown()
{
  this->StopThread();
  this->in_dev->Unsubscribe(this->InQueue);
  return 0;
}

////////////////////////////////////////////////////////////////////////////////
int MaxRangeFilter::ProcessMessage(QueuePointer & resp_queue,
                                   player_msghdr * hdr,
                                   void * data)
{
  // 1a) Barrido del láser: las lecturas al alcance máximo pasan a FAR_RANGE
  // (se mira interf porque PLAYER_LASER_DATA_SCAN y PLAYER_SONAR_DATA_RANGES valen los dos 1)
  if (this->interf == PLAYER_LASER_CODE &&
      Message::MatchMessage(hdr, PLAYER_MSGTYPE_DATA,
                            PLAYER_LASER_DATA_SCAN, this->in_addr))
  {
    player_laser_data_t* in = (player_laser_data_t*) data;

    float* ranges = new float[in->ranges_count];
    for (uint32_t i = 0; i < in->ranges_count; i++)
      ranges[i] = (in->ranges[i] >= in->max_range - EPS) ? FAR_RANGE : in->ranges[i];

    player_laser_data_t out = *in;
    out.ranges = ranges;
    this->Publish(this->out_addr, PLAYER_MSGTYPE_DATA, PLAYER_LASER_DATA_SCAN,
                  &out, 0, &hdr->timestamp);
    delete [] ranges;
    return 0;
  }

  // 1b) Lectura del sonar: igual, con el alcance dado en el .cfg
  if (this->interf == PLAYER_SONAR_CODE &&
      Message::MatchMessage(hdr, PLAYER_MSGTYPE_DATA,
                            PLAYER_SONAR_DATA_RANGES, this->in_addr))
  {
    player_sonar_data_t* in = (player_sonar_data_t*) data;

    float* ranges = new float[in->ranges_count];
    for (uint32_t i = 0; i < in->ranges_count; i++)
      ranges[i] = (in->ranges[i] >= this->sonar_max_range - EPS) ? FAR_RANGE : in->ranges[i];

    player_sonar_data_t out;
    out.ranges_count = in->ranges_count;
    out.ranges = ranges;
    this->Publish(this->out_addr, PLAYER_MSGTYPE_DATA, PLAYER_SONAR_DATA_RANGES,
                  &out, 0, &hdr->timestamp);
    delete [] ranges;
    return 0;
  }

  // 2) Peticiones (geometría del sensor): se reenvían al sensor de entrada
  if (hdr->type == PLAYER_MSGTYPE_REQ &&
      Device::MatchDeviceAddress(hdr->addr, this->out_addr))
  {
    Message* reply = this->in_dev->Request(this->InQueue, hdr->type, hdr->subtype,
                                           data, 0, &hdr->timestamp);
    if (!reply)
      return -1;

    player_msghdr_t* rh = reply->GetHeader();
    this->Publish(this->out_addr, resp_queue, rh->type, rh->subtype,
                  reply->GetPayload(), 0, &rh->timestamp);
    delete reply;
    return 0;
  }

  return -1;
}

////////////////////////////////////////////////////////////////////////////////
void MaxRangeFilter::Main()
{
  for (;;)
  {
    pthread_testcancel();
    this->Wait();
    this->ProcessMessages();
  }
}

////////////////////////////////////////////////////////////////////////////////
Driver* MaxRangeFilter_Init(ConfigFile* cf, int section)
{
  return (Driver*) (new MaxRangeFilter(cf, section));
}

extern "C" {
  int player_driver_init(DriverTable* table)
  {
    table->AddDriver("max_range_filter", MaxRangeFilter_Init);
    return 0;
  }
}

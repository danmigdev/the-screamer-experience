#pragma once

#include "Common.h"

#include <array>
#include <atomic>
#include <deque>
#include <mutex>
#include <thread>

// UDP multiplayer: protocol, socket, host / client session, interpolation buffers, statistics.
// The protocol is documented in docs/plans/20261129_002750_player_multiplayer.md.
namespace net
{
constexpr uint32_t kMagic = 0x5854524Fu; // "ORTX"
constexpr uint8_t kVersion = 1;
constexpr int kMaxPlayers = 7;
constexpr int kMaxSlots = 16; // cars per snapshot (the scene has at most 10)
constexpr double kTimeout = 5.0;

enum MsgType : uint8_t
{
    kHello = 1,
    kWelcome = 2,
    kReject = 3,
    kState = 4,
    kSnapshot = 5,
    kBye = 6,
};
enum Phase : uint8_t
{
    kLobby = 0,     // waiting for players, clock frozen at -countdown
    kCountdown = 1, // clock -countdown..0
    kRace = 2,
};
enum CarFlags : uint8_t
{
    kFlagBraking = 1,
    kFlagThrust = 2,
    kFlagHuman = 4,
    kFlagFinished = 8,
    kFlagAirborne = 16,
};
enum RejectReason : uint8_t
{
    kRejectFull = 1,
    kRejectTrack = 2,
};

#pragma pack(push, 1)
struct Header
{
    uint32_t magic;
    uint8_t version;
    uint8_t type;
    uint16_t seq;
};
// Generic car state: transform + velocity + visual fields (independent of the driving model).
struct CarRecord
{
    float t;            // race time the state is valid at (s)
    float pos[3];       // road contact point under the car (m)
    int16_t rot[4];     // chassis quaternion x, y, z, w (x 32767)
    int16_t vel[3];     // m/s x 100
    int16_t speed;      // signed speed along the heading, m/s x 100
    int8_t steer, slip; // rad x 100
    int8_t roll, pitch; // visual body lean, rad x 100
    uint8_t flags;      // CarFlags
    uint8_t slot;
    float progress;     // laps since the start (ranking)
};
struct HelloMsg
{
    Header h;
    uint32_t nonce;
    uint32_t trackHash;
};
struct WelcomeMsg
{
    Header h;
    uint32_t nonce;
    uint8_t slot, maxPlayers, carCount, laps;
    uint32_t trackHash;
};
struct RejectMsg
{
    Header h;
    uint32_t nonce;
    uint8_t reason;
};
struct StateMsg
{
    Header h;
    uint8_t slot, pad;
    uint16_t rttMs;      // the client's measured round trip, shown in the players list
    uint32_t sendTimeMs; // client clock, echoed back for the round trip
    CarRecord car;
};
struct SnapshotHead
{
    Header h;
    uint8_t phase, carCount;
    uint16_t humanMask;  // slots driven by players
    float raceTime;      // host race clock when sent
    uint32_t echoTimeMs; // last sendTimeMs received from this client
    uint16_t echoHoldMs; // how long the host held it
    uint16_t pad;
    uint16_t pingMs[8];  // round trip per player slot
    // followed by carCount CarRecords
};
struct ByeMsg
{
    Header h;
    uint8_t slot;
};
#pragma pack(pop)
static_assert(sizeof(CarRecord) == 42, "protocol");
static_assert(sizeof(StateMsg) == 58, "protocol");
static_assert(sizeof(SnapshotHead) == 40, "protocol");

struct Endpoint
{
    uint32_t ip = 0; // network order
    uint16_t port = 0;
    bool operator==(const Endpoint& o) const { return ip == o.ip && port == o.port; }
    std::string ToString() const;
};

// Interpolated car state (decoded record).
struct CarSample
{
    float t = 0.0f;
    DirectX::XMFLOAT3 pos = {};
    DirectX::XMFLOAT4 rot = {0, 0, 0, 1};
    DirectX::XMFLOAT3 vel = {};
    float speed = 0, steer = 0, slip = 0, roll = 0, pitch = 0, progress = 0;
    uint8_t flags = 0;
};
CarRecord Encode(const CarSample& s, uint8_t slot);
CarSample Decode(const CarRecord& r);

class Session
{
public:
    enum class Role
    {
        None,
        Host,
        Client
    };
    ~Session();

    // address: "PORT" (all interfaces) or "IP:PORT" (that interface only, e.g. 127.0.0.1 for
    // local tests: no firewall prompt).
    bool StartHost(const std::string& address, uint32_t trackHash, int carCount, int laps);
    // A client of a loopback host binds to the loopback interface too.
    bool StartMatch(const std::string& server, uint32_t trackHash, int carCount, int laps);
    bool StartClient(const std::string& hostAndPort, uint32_t trackHash);
    // Optional network simulation for tests: random loss on send, added delay on receive.
    void SetSimulation(float lagMs, float lossPercent);
    // Tests: Shutdown() without the goodbye, as if the process had crashed.
    void SetSilentExit(bool silent) { silentExit_ = silent; }
    void Shutdown(); // says goodbye

    // Receives everything pending; now = local wall clock (s).
    void Poll(double now);
    Role GetRole() const { return role_; }

    // ---- host
    // Slots that joined / left since the last call.
    std::vector<int> TakeJoined();
    std::vector<int> TakeLeft();
    int PlayerCount() const; // including the host
    bool IsHumanSlot(int slot) const;
    void SendSnapshots(double now, uint8_t phase, float raceTime, const std::vector<CarRecord>& cars);
    // Latest record received from a player slot (relayed unchanged in snapshots).
    bool LatestRecord(int slot, CarRecord& out) const;

    // ---- client
    int LocalSlot() const { return slot_; }
    bool Welcomed() const { return slot_ >= 0; }
    bool HostLost() const { return hostLost_; }
    bool Rejected() const { return rejected_; }
    uint8_t HostPhase() const { return phase_; }
    // Host race clock estimated at local time now (frozen while in the lobby).
    double HostClock(double now) const;
    bool ClockValid() const { return clockValid_; }
    void SendState(double now, const CarRecord& car);
    uint16_t HumanMask() const { return humanMask_; }
    // The host's latest record of our own slot (the AI car a player joining mid-race takes over).
    bool OwnRecord(CarRecord& out) const
    {
        out = ownRecord_;
        return hasOwnRecord_;
    }
    float RttMs() const { return rttMs_; }
    // Round trip per player slot (host: reported by the clients; client: from the snapshots).
    uint16_t PingMs(int slot) const { return slot >= 0 && slot < 8 ? ping_[size_t(slot)] : 0; }

    // ---- both
    // State of a remote car at race time t: interpolated between the received states,
    // extrapolated up to 150 ms past the newest one (300 ms before the oldest). False when
    // nothing was received.
    bool Sample(int slot, double t, CarSample& out) const;
    bool HasData(int slot) const { return slot >= 0 && slot < kMaxSlots && !history_[size_t(slot)].empty(); }
    // Race time of the newest state received for a slot (-1e9 if none).
    double NewestTime(int slot) const { return HasData(slot) ? double(history_[size_t(slot)].back().t) : -1e9; }
    void ClearHistory(int slot);
    // Logs packet rates, bandwidth, loss and round trip every `period` seconds.
    void LogStats(double now, double period);

private:
    struct Peer
    {
        bool active = false;
        Endpoint ep;
        uint32_t nonce = 0;
        double lastRecv = 0.0;
        uint32_t lastSendMs = 0; // client's clock in its last STATE
        double lastSendRecv = 0.0;
        uint16_t lastSeq = 0;
        bool seqValid = false;
    };
    struct RxPacket
    {
        double time; // arrival (QPC seconds), + the simulated delay
        Endpoint from;
        std::vector<uint8_t> data;
    };
    bool Startup(); // Winsock
    bool OpenSocket(uint32_t bindIp, uint16_t port); // bindIp in network order
    void SendRaw(const Endpoint& to, const void* data, size_t size);
    void StartReceiver();
    void HandleHost(const Endpoint& from, const uint8_t* data, size_t size, double now);
    void HandleClient(const Endpoint& from, const uint8_t* data, size_t size, double now);
    void Push(int slot, const CarRecord& r);
    void DropPeer(int slot, const char* why);
    void CountSeq(uint16_t seq, uint16_t& last, bool& valid);
    static Header MakeHeader(uint8_t type, uint16_t seq);
    static uint32_t NowMs(double now) { return static_cast<uint32_t>(now * 1000.0); }

    Role role_ = Role::None;
    uintptr_t sock_ = ~uintptr_t(0);
    bool wsa_ = false;
    bool online_ = false;
    std::atomic<bool> disconnected_{false};
    std::vector<uint8_t> pending_;
    void FlushRelay();
    void RelayReceiver();
    uint32_t trackHash_ = 0;
    uint16_t snapshotSeqOut_ = 0, stateSeqOut_ = 0;
    bool silentHostWarned_ = false, silentExit_ = false;
    int carCount_ = 0, laps_ = 3;

    // host
    std::array<Peer, kMaxPlayers> peers_; // index = slot (0 = host itself, unused)
    std::vector<int> joined_, left_;
    std::array<CarRecord, kMaxSlots> latest_ = {};
    std::array<bool, kMaxSlots> hasLatest_ = {};

    // client
    Endpoint host_;
    uint32_t nonce_ = 0;
    int slot_ = -1;
    bool rejected_ = false, hostLost_ = false;
    double lastHello_ = -1.0, hostLastRecv_ = 0.0, joinStart_ = 0.0;
    uint8_t phase_ = kLobby;
    uint16_t humanMask_ = 0;
    float hostRaceTime_ = 0.0f;
    double offset_ = 0.0; // host clock - local clock
    bool clockValid_ = false;
    float rttMs_ = 0.0f;
    uint16_t snapSeq_ = 0;
    bool snapSeqValid_ = false;
    CarRecord ownRecord_ = {};
    bool hasOwnRecord_ = false;

    std::array<uint16_t, 8> ping_ = {};
    std::array<std::deque<CarRecord>, kMaxSlots> history_;

    // simulation
    float lagMs_ = 0.0f, lossPercent_ = 0.0f;
    uint32_t rng_ = 0x2545F491u;
    // receive thread
    std::thread rxThread_;
    std::atomic<bool> rxStop_{false};
    std::mutex rxMutex_;
    std::vector<RxPacket> rxQueue_; // filled by the thread
    std::vector<RxPacket> rxHeld_;  // main thread: waiting for their (simulated) arrival time

    // statistics (since the last log)
    double statsStart_ = -1.0;
    uint32_t txPackets_ = 0, rxPackets_ = 0, txBytes_ = 0, rxBytes_ = 0, lost_ = 0, simDropped_ = 0;
};
} // namespace net

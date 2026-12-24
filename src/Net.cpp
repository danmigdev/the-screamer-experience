#include "Net.h"

#include <winsock2.h>
#include <ws2tcpip.h>
#include <mstcpip.h>

#ifndef SIO_UDP_CONNRESET
#define SIO_UDP_CONNRESET _WSAIOW(IOC_VENDOR, 12)
#endif

#include <cmath>
#include <cstdlib>
#include <cstring>

using namespace DirectX;

namespace net
{
namespace
{
constexpr uintptr_t kNoSocket = ~uintptr_t(0);
SOCKET Sock(uintptr_t s) { return static_cast<SOCKET>(s); }

int16_t Q16(float v, float scale)
{
    const float q = std::round(v * scale);
    return static_cast<int16_t>(q > 32767.0f ? 32767.0f : (q < -32767.0f ? -32767.0f : q));
}
int8_t Q8(float v)
{
    const float q = std::round(v * 100.0f);
    return static_cast<int8_t>(q > 127.0f ? 127.0f : (q < -127.0f ? -127.0f : q));
}
float Lerp(float a, float b, float t) { return a + (b - a) * t; }
const char* PhaseName(uint8_t p) { return p == kLobby ? "lobby" : (p == kCountdown ? "countdown" : "race"); }
double QpcSeconds() // same time base as the race (RaceSession::WallNow)
{
    static const double freq = [] {
        LARGE_INTEGER f;
        QueryPerformanceFrequency(&f);
        return double(f.QuadPart);
    }();
    LARGE_INTEGER c;
    QueryPerformanceCounter(&c);
    return double(c.QuadPart) / freq;
}
} // namespace

std::string Endpoint::ToString() const
{
    in_addr a = {};
    a.s_addr = ip;
    char buf[64] = {};
    inet_ntop(AF_INET, &a, buf, sizeof(buf));
    return std::string(buf) + ":" + std::to_string(ntohs(port));
}

CarRecord Encode(const CarSample& s, uint8_t slot)
{
    CarRecord r = {};
    r.t = s.t;
    r.pos[0] = s.pos.x;
    r.pos[1] = s.pos.y;
    r.pos[2] = s.pos.z;
    XMFLOAT4 q;
    XMStoreFloat4(&q, XMQuaternionNormalize(XMLoadFloat4(&s.rot)));
    r.rot[0] = Q16(q.x, 32767.0f);
    r.rot[1] = Q16(q.y, 32767.0f);
    r.rot[2] = Q16(q.z, 32767.0f);
    r.rot[3] = Q16(q.w, 32767.0f);
    r.vel[0] = Q16(s.vel.x, 100.0f);
    r.vel[1] = Q16(s.vel.y, 100.0f);
    r.vel[2] = Q16(s.vel.z, 100.0f);
    r.speed = Q16(s.speed, 100.0f);
    r.steer = Q8(s.steer);
    r.slip = Q8(s.slip);
    r.roll = Q8(s.roll);
    r.pitch = Q8(s.pitch);
    r.flags = s.flags;
    r.slot = slot;
    r.progress = s.progress;
    return r;
}

CarSample Decode(const CarRecord& r)
{
    CarSample s;
    s.t = r.t;
    s.pos = XMFLOAT3(r.pos[0], r.pos[1], r.pos[2]);
    XMStoreFloat4(&s.rot, XMQuaternionNormalize(XMVectorSet(r.rot[0] / 32767.0f, r.rot[1] / 32767.0f,
                                                            r.rot[2] / 32767.0f, r.rot[3] / 32767.0f)));
    s.vel = XMFLOAT3(r.vel[0] / 100.0f, r.vel[1] / 100.0f, r.vel[2] / 100.0f);
    s.speed = r.speed / 100.0f;
    s.steer = r.steer / 100.0f;
    s.slip = r.slip / 100.0f;
    s.roll = r.roll / 100.0f;
    s.pitch = r.pitch / 100.0f;
    s.flags = r.flags;
    s.progress = r.progress;
    return s;
}

Session::~Session() { Shutdown(); }

Header Session::MakeHeader(uint8_t type, uint16_t seq)
{
    Header h;
    h.magic = kMagic;
    h.version = kVersion;
    h.type = type;
    h.seq = seq;
    return h;
}

bool Session::Startup()
{
    if (wsa_) return true;
    WSADATA wsa;
    if (WSAStartup(MAKEWORD(2, 2), &wsa) != 0)
    {
        LogError("[net] WSAStartup failed");
        return false;
    }
    wsa_ = true;
    return true;
}

bool Session::OpenSocket(uint32_t bindIp, uint16_t port)
{
    if (!Startup()) return false;
    SOCKET s = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    if (s == INVALID_SOCKET)
    {
        LogError("[net] socket() failed (%d)", WSAGetLastError());
        return false;
    }
    u_long nonBlocking = 1;
    ioctlsocket(s, FIONBIO, &nonBlocking);
    // An ICMP "port unreachable" (a peer that quit) must not fail the next recvfrom.
    BOOL report = FALSE;
    DWORD bytes = 0;
    WSAIoctl(s, SIO_UDP_CONNRESET, &report, sizeof(report), nullptr, 0, &bytes, nullptr, nullptr);
    sockaddr_in a = {};
    a.sin_family = AF_INET;
    a.sin_addr.s_addr = bindIp;
    a.sin_port = htons(port);
    if (bind(s, reinterpret_cast<sockaddr*>(&a), sizeof(a)) == SOCKET_ERROR)
    {
        Endpoint ep;
        ep.ip = bindIp;
        ep.port = htons(port);
        LogError("[net] cannot bind UDP %s (%d)", ep.ToString().c_str(), WSAGetLastError());
        closesocket(s);
        return false;
    }
    sock_ = static_cast<uintptr_t>(s);
    return true;
}

bool Session::StartHost(const std::string& address, uint32_t trackHash, int carCount, int laps)
{
    const size_t colon = address.rfind(':');
    const std::string ip = colon == std::string::npos ? std::string() : address.substr(0, colon);
    const int port = std::atoi(address.c_str() + (colon == std::string::npos ? 0 : colon + 1));
    in_addr bindIp = {};
    bindIp.s_addr = htonl(INADDR_ANY);
    if (port <= 0 || port > 65535 || (!ip.empty() && inet_pton(AF_INET, ip.c_str(), &bindIp) != 1))
    {
        LogError("[net] --host expects PORT or IP:PORT, got %s", address.c_str());
        return false;
    }
    if (!OpenSocket(bindIp.s_addr, static_cast<uint16_t>(port))) return false;
    StartReceiver();
    role_ = Role::Host;
    trackHash_ = trackHash;
    carCount_ = carCount;
    laps_ = laps;
    Endpoint ep;
    ep.ip = bindIp.s_addr;
    ep.port = htons(static_cast<uint16_t>(port));
    LogInfo("[net] hosting on UDP %s: up to %d players, %d cars, track %08X", ep.ToString().c_str(),
            std::min(kMaxPlayers, carCount), carCount, trackHash);
    return true;
}

bool Session::StartClient(const std::string& hostAndPort, uint32_t trackHash)
{
    const size_t colon = hostAndPort.rfind(':');
    if (colon == std::string::npos || colon == 0)
    {
        LogError("[net] --join expects IP:PORT, got %s", hostAndPort.c_str());
        return false;
    }
    const std::string host = hostAndPort.substr(0, colon), port = hostAndPort.substr(colon + 1);
    if (!Startup()) return false;
    addrinfo hints = {}, *res = nullptr;
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_DGRAM;
    if (getaddrinfo(host.c_str(), port.c_str(), &hints, &res) != 0 || !res)
    {
        LogError("[net] cannot resolve %s", hostAndPort.c_str());
        return false;
    }
    const sockaddr_in* a = reinterpret_cast<const sockaddr_in*>(res->ai_addr);
    host_.ip = a->sin_addr.s_addr;
    host_.port = a->sin_port;
    freeaddrinfo(res);
    const bool loopback = (ntohl(host_.ip) >> 24) == 127;
    if (!OpenSocket(htonl(loopback ? INADDR_LOOPBACK : INADDR_ANY), 0)) return false;
    StartReceiver();
    role_ = Role::Client;
    trackHash_ = trackHash;
    LARGE_INTEGER c;
    QueryPerformanceCounter(&c);
    nonce_ = static_cast<uint32_t>(c.QuadPart * 2654435761ull) ^ GetCurrentProcessId();
    LogInfo("[net] joining %s (track %08X)", host_.ToString().c_str(), trackHash);
    return true;
}

// A TCP connection to the rendezvous service carries complete race datagrams.
// Each peer has a room-local number. The relay never supplies an IP to forward to.
bool Session::StartMatch(const std::string& server, uint32_t trackHash, int carCount, int laps)
{
    const size_t slash = server.find('/');
    const std::string address = server.substr(0, slash);
    const std::string room = slash == std::string::npos ? "" : server.substr(slash + 1);
    const size_t colon = address.rfind(':');
    if (colon == std::string::npos || !colon || colon + 1 == address.size() || room.size() > 24 ||
        room.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-") != std::string::npos ||
        address.find_first_not_of("0123456789", colon + 1) != std::string::npos ||
        carCount < 2 || carCount > kMaxSlots || laps < 1 || laps > 20 || !Startup())
    {
        LogError("[match] expected server:port[/room] and a multiplayer grid");
        return false;
    }
    const std::string port = address.substr(colon + 1);
    if (port.size() > 5 || std::atoi(port.c_str()) < 1 || std::atoi(port.c_str()) > 65535) return false;
    addrinfo hints = {}, *res = nullptr;
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_STREAM;
    if (getaddrinfo(address.substr(0, colon).c_str(), port.c_str(), &hints, &res) != 0 || !res) return false;
    SOCKET s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    u_long flag = 1;
    const bool created = s != INVALID_SOCKET && ioctlsocket(s, FIONBIO, &flag) == 0;
    bool ok = created && connect(s, res->ai_addr, int(res->ai_addrlen)) == 0;
    const int error = WSAGetLastError();
    freeaddrinfo(res);
    if (!ok && created && error == WSAEWOULDBLOCK)
    {
        fd_set writable, failed;
        FD_ZERO(&writable); FD_SET(s, &writable);
        failed = writable;
        timeval timeout = {3, 0};
        ok = select(0, nullptr, &writable, &failed, &timeout) > 0 && FD_ISSET(s, &writable) && !FD_ISSET(s, &failed);
    }
    // Fixed size, little-endian registration. No names or game content travel in it.
    uint8_t hello[36] = {'T', 'S', 'E', 1};
    std::memcpy(hello + 4, &trackHash, 4);
    hello[8] = uint8_t(carCount);
    hello[9] = uint8_t(laps);
    hello[10] = kVersion;
    hello[11] = uint8_t(room.size());
    std::memcpy(hello + 12, room.data(), room.size());
    uint8_t id = 255;
    if (ok)
    {
        BOOL fast = TRUE;
        setsockopt(s, IPPROTO_TCP, TCP_NODELAY, reinterpret_cast<const char*>(&fast), sizeof(fast));
        fd_set readable;
        FD_ZERO(&readable); FD_SET(s, &readable);
        timeval timeout = {3, 0};
        ok = send(s, reinterpret_cast<const char*>(hello), sizeof(hello), 0) == sizeof(hello) &&
             select(0, &readable, nullptr, nullptr, &timeout) > 0 &&
             recv(s, reinterpret_cast<char*>(&id), 1, 0) == 1 && id < std::min(kMaxPlayers, carCount);
    }
    if (!ok)
    {
        if (s != INVALID_SOCKET) closesocket(s);
        LogError("[match] lobby unavailable or full at %s", address.c_str());
        return false;
    }
    sock_ = uintptr_t(s);
    trackHash_ = trackHash;
    carCount_ = carCount;
    laps_ = laps;
    online_ = true;
    disconnected_ = false;
    role_ = id == 0 ? Role::Host : Role::Client;
    host_ = {htonl(INADDR_LOOPBACK), htons(1)};
    nonce_ = GetTickCount() ^ GetCurrentProcessId();
    StartReceiver();
    LogInfo("[match] %s on %s, peer %u, track %08X, %d laps", id ? "joining" : "hosting", address.c_str(), id, trackHash, laps);
    return true;
}

void Session::FlushRelay()
{
    while (!pending_.empty() && !disconnected_)
    {
        const int n = send(Sock(sock_), reinterpret_cast<const char*>(pending_.data()), int(pending_.size()), 0);
        if (n > 0) pending_.erase(pending_.begin(), pending_.begin() + n);
        else if (n == SOCKET_ERROR && WSAGetLastError() == WSAEWOULDBLOCK) break;
        else disconnected_ = true;
    }
}

void Session::RelayReceiver()
{
    std::vector<uint8_t> batch;
    uint8_t bytes[4096];
    while (!rxStop_ && !disconnected_)
    {
        fd_set set;
        FD_ZERO(&set); FD_SET(Sock(sock_), &set);
        timeval timeout = {0, 20000};
        const int ready = select(0, &set, nullptr, nullptr, &timeout);
        if (ready == 0) continue;
        if (ready < 0) break;
        const int n = recv(Sock(sock_), reinterpret_cast<char*>(bytes), sizeof(bytes), 0);
        if (n < 0 && WSAGetLastError() == WSAEWOULDBLOCK) continue;
        if (n <= 0) break;
        batch.insert(batch.end(), bytes, bytes + n);
        size_t used = 0;
        while (batch.size() - used >= 3)
        {
            const unsigned id = batch[used];
            const size_t size = batch[used + 1] + 256u * batch[used + 2];
            if (id >= kMaxPlayers || (id == 0) != (role_ == Role::Client) || size < sizeof(Header) || size > 1024)
            {
                disconnected_ = true;
                return;
            }
            if (batch.size() - used < 3 + size) break;
            RxPacket p;
            p.from = {htonl(INADDR_LOOPBACK), htons(static_cast<uint16_t>(id + 1))};
            p.time = QpcSeconds();
            p.data.assign(batch.begin() + used + 3, batch.begin() + used + 3 + size);
            used += 3 + size;
            std::lock_guard<std::mutex> lock(rxMutex_);
            if (rxQueue_.size() < 512) rxQueue_.push_back(std::move(p));
        }
        batch.erase(batch.begin(), batch.begin() + used);
    }
    disconnected_ = true;
}

void Session::SetSimulation(float lagMs, float lossPercent)
{
    lagMs_ = std::max(0.0f, lagMs);
    lossPercent_ = std::max(0.0f, std::min(100.0f, lossPercent));
    if (lagMs_ > 0.0f || lossPercent_ > 0.0f)
        LogInfo("[net] simulating %.1f%% loss on send and %.0f ms delay on receive", lossPercent_, lagMs_);
}

void Session::Shutdown()
{
    if (sock_ == kNoSocket)
    {
        if (wsa_) WSACleanup();
        wsa_ = false;
        return;
    }
    ByeMsg bye = {};
    if (silentExit_ && role_ != Role::None) LogInfo("[net] leaving without a goodbye (test)");
    for (int repeat = 0; repeat < (silentExit_ || online_ ? 0 : 3); ++repeat)
    {
        if (role_ == Role::Client && slot_ >= 0 && !hostLost_)
        {
            bye.h = MakeHeader(kBye, 0);
            bye.slot = static_cast<uint8_t>(slot_);
            sockaddr_in to = {};
            to.sin_family = AF_INET;
            to.sin_addr.s_addr = host_.ip;
            to.sin_port = host_.port;
            sendto(Sock(sock_), reinterpret_cast<const char*>(&bye), sizeof(bye), 0, reinterpret_cast<sockaddr*>(&to),
                   sizeof(to));
        }
        if (role_ == Role::Host)
        {
            for (int s = 1; s < kMaxPlayers; ++s)
            {
                if (!peers_[size_t(s)].active) continue;
                bye.h = MakeHeader(kBye, 0);
                bye.slot = 0;
                sockaddr_in to = {};
                to.sin_family = AF_INET;
                to.sin_addr.s_addr = peers_[size_t(s)].ep.ip;
                to.sin_port = peers_[size_t(s)].ep.port;
                sendto(Sock(sock_), reinterpret_cast<const char*>(&bye), sizeof(bye), 0,
                       reinterpret_cast<sockaddr*>(&to), sizeof(to));
            }
        }
    }
    if (role_ != Role::None) LogInfo("[net] session closed");
    rxStop_ = true;
    if (online_) shutdown(Sock(sock_), SD_BOTH);
    if (rxThread_.joinable()) rxThread_.join();
    closesocket(Sock(sock_));
    pending_.clear();
    online_ = false;
    sock_ = kNoSocket;
    if (wsa_) WSACleanup();
    wsa_ = false;
    role_ = Role::None;
}

void Session::SendRaw(const Endpoint& to, const void* data, size_t size)
{
    if (sock_ == kNoSocket) return;
    if (lossPercent_ > 0.0f)
    {
        rng_ = rng_ * 1664525u + 1013904223u;
        if (float(rng_ >> 8) / float(1u << 24) * 100.0f < lossPercent_)
        {
            ++simDropped_;
            return;
        }
    }
    if (online_)
    {
        if (disconnected_ || !to.port || size > 1024) return;
        if (pending_.size() + size + 3 > 65536) { disconnected_ = true; return; }
        pending_.push_back(uint8_t(ntohs(to.port) - 1));
        pending_.push_back(uint8_t(size));
        pending_.push_back(uint8_t(size >> 8));
        auto first = static_cast<const uint8_t*>(data);
        pending_.insert(pending_.end(), first, first + size);
        ++txPackets_;
        txBytes_ += uint32_t(size);
        FlushRelay();
        return;
    }
    sockaddr_in a = {};
    a.sin_family = AF_INET;
    a.sin_addr.s_addr = to.ip;
    a.sin_port = to.port;
    if (sendto(Sock(sock_), static_cast<const char*>(data), int(size), 0, reinterpret_cast<sockaddr*>(&a), sizeof(a)) !=
        SOCKET_ERROR)
    {
        ++txPackets_;
        txBytes_ += uint32_t(size);
    }
}

// Receive thread: packets are time-stamped when they arrive, not when the frame loop gets to
// them (a frame-loop stamp is late by up to a frame, by an amount that depends on the phase
// between the processes' frames: a clock bias of several ms).
void Session::StartReceiver()
{
    rxStop_ = false;
    rxThread_ = std::thread([this] {
        if (online_) return RelayReceiver();
        std::vector<uint8_t> buf(2048);
        while (!rxStop_)
        {
            fd_set set;
            FD_ZERO(&set);
            FD_SET(Sock(sock_), &set);
            timeval tv = {0, 20000};
            const int ready = select(0, &set, nullptr, nullptr, &tv);
            if (ready == SOCKET_ERROR)
            {
                Sleep(5);
                continue;
            }
            if (ready == 0) continue;
            for (;;)
            {
                sockaddr_in from = {};
                int fromLen = sizeof(from);
                const int n = recvfrom(Sock(sock_), reinterpret_cast<char*>(buf.data()), int(buf.size()), 0,
                                       reinterpret_cast<sockaddr*>(&from), &fromLen);
                if (n == SOCKET_ERROR)
                {
                    const int err = WSAGetLastError();
                    if (err == WSAECONNRESET || err == WSAEMSGSIZE) continue;
                    break; // WSAEWOULDBLOCK: nothing more
                }
                RxPacket p;
                p.time = QpcSeconds();
                p.from.ip = from.sin_addr.s_addr;
                p.from.port = from.sin_port;
                p.data.assign(buf.begin(), buf.begin() + n);
                std::lock_guard<std::mutex> lock(rxMutex_);
                if (rxQueue_.size() < 512) rxQueue_.push_back(std::move(p));
            }
        }
    });
}

void Session::CountSeq(uint16_t seq, uint16_t& last, bool& valid)
{
    if (valid)
    {
        const uint16_t gap = static_cast<uint16_t>(seq - last);
        if (gap == 0 || gap > 0x8000) return; // duplicate or late
        lost_ += gap - 1u;
    }
    last = seq;
    valid = true;
}

void Session::Push(int slot, const CarRecord& r)
{
    if (slot < 0 || slot >= kMaxSlots) return;
    auto& h = history_[size_t(slot)];
    if (!h.empty() && r.t <= h.back().t)
    {
        if (r.t > h.back().t - 2.0f) return; // duplicate or out of order
        h.clear();                           // the clock went back: start over
    }
    h.push_back(r);
    while (h.size() > 64) h.pop_front();
}

void Session::ClearHistory(int slot)
{
    if (slot >= 0 && slot < kMaxSlots) history_[size_t(slot)].clear();
}

bool Session::Sample(int slot, double t, CarSample& out) const
{
    if (!HasData(slot)) return false;
    const auto& h = history_[size_t(slot)];
    if (t <= h.front().t)
    {
        // Before the first state (a player who just took over a moving AI car): back along
        // its velocity, so the car does not stop while the delay catches up.
        out = Decode(h.front());
        const float dt = static_cast<float>(std::min(double(h.front().t) - t, 0.3));
        out.pos.x -= out.vel.x * dt;
        out.pos.y -= out.vel.y * dt;
        out.pos.z -= out.vel.z * dt;
        return true;
    }
    if (t >= h.back().t)
    {
        out = Decode(h.back());
        const float dt = static_cast<float>(std::min(t - double(h.back().t), 0.15));
        out.pos.x += out.vel.x * dt;
        out.pos.y += out.vel.y * dt;
        out.pos.z += out.vel.z * dt;
        return true;
    }
    size_t i = h.size() - 2;
    while (i > 0 && double(h[i].t) > t) --i;
    const CarSample a = Decode(h[i]), b = Decode(h[i + 1]);
    const float f = static_cast<float>((t - a.t) / std::max(1e-6, double(b.t - a.t)));
    out = a;
    out.t = static_cast<float>(t);
    out.pos = XMFLOAT3(Lerp(a.pos.x, b.pos.x, f), Lerp(a.pos.y, b.pos.y, f), Lerp(a.pos.z, b.pos.z, f));
    out.vel = XMFLOAT3(Lerp(a.vel.x, b.vel.x, f), Lerp(a.vel.y, b.vel.y, f), Lerp(a.vel.z, b.vel.z, f));
    XMVECTOR qa = XMLoadFloat4(&a.rot), qb = XMLoadFloat4(&b.rot);
    if (XMVectorGetX(XMVector4Dot(qa, qb)) < 0.0f) qb = XMVectorNegate(qb);
    XMStoreFloat4(&out.rot, XMQuaternionNormalize(XMVectorLerp(qa, qb, f)));
    out.speed = Lerp(a.speed, b.speed, f);
    out.steer = Lerp(a.steer, b.steer, f);
    out.slip = Lerp(a.slip, b.slip, f);
    out.roll = Lerp(a.roll, b.roll, f);
    out.pitch = Lerp(a.pitch, b.pitch, f);
    out.progress = Lerp(a.progress, b.progress, f);
    out.flags = f < 0.5f ? a.flags : b.flags;
    return true;
}

void Session::Poll(double now)
{
    if (sock_ == kNoSocket) return;
    if (online_)
    {
        FlushRelay();
        if (disconnected_ && !hostLost_)
        {
            hostLost_ = true;
            LogWarn("[match] lobby connection closed");
        }
    }
    if (statsStart_ < 0.0) statsStart_ = now;

    if (role_ == Role::Client && slot_ < 0 && !rejected_)
    {
        if (joinStart_ == 0.0) joinStart_ = now;
        if (lastHello_ < 0.0 || now - lastHello_ >= 0.5)
        {
            HelloMsg m = {};
            m.h = MakeHeader(kHello, 0);
            m.nonce = nonce_;
            m.trackHash = trackHash_;
            SendRaw(host_, &m, sizeof(m));
            lastHello_ = now;
        }
        if (!silentHostWarned_ && now - joinStart_ > 10.0)
        {
            LogWarn("[net] no answer from %s yet (still trying)", host_.ToString().c_str());
            silentHostWarned_ = true;
        }
    }

    {
        std::lock_guard<std::mutex> lock(rxMutex_);
        for (RxPacket& p : rxQueue_)
        {
            p.time += lagMs_ / 1000.0; // simulated delay
            rxHeld_.push_back(std::move(p));
        }
        rxQueue_.clear();
    }
    std::vector<RxPacket> ready, held;
    for (RxPacket& p : rxHeld_) (p.time <= now ? ready : held).push_back(std::move(p));
    rxHeld_.swap(held);
    std::stable_sort(ready.begin(), ready.end(), [](const RxPacket& x, const RxPacket& y) { return x.time < y.time; });
    for (const RxPacket& p : ready)
    {
        ++rxPackets_;
        rxBytes_ += uint32_t(p.data.size());
        if (p.data.size() < sizeof(Header)) continue;
        Header h;
        std::memcpy(&h, p.data.data(), sizeof(h));
        if (h.magic != kMagic || h.version != kVersion) continue;
        if (role_ == Role::Host) HandleHost(p.from, p.data.data(), p.data.size(), p.time);
        else HandleClient(p.from, p.data.data(), p.data.size(), p.time);
    }

    if (role_ == Role::Host)
    {
        for (int s = 1; s < kMaxPlayers; ++s)
            if (peers_[size_t(s)].active && now - peers_[size_t(s)].lastRecv > kTimeout)
            {
                char why[96];
                snprintf(why, sizeof(why), "timed out (silent for %.2f s, last packet at wall %.3f s)",
                         now - peers_[size_t(s)].lastRecv, peers_[size_t(s)].lastRecv);
                DropPeer(s, why);
            }
    }
    else if (role_ == Role::Client && slot_ >= 0 && !hostLost_ && now - hostLastRecv_ > kTimeout)
    {
        hostLost_ = true;
        LogWarn("[net] host timed out (silent for %.2f s, last packet at wall %.3f s)", now - hostLastRecv_,
                hostLastRecv_);
    }
}

void Session::HandleHost(const Endpoint& from, const uint8_t* data, size_t size, double now)
{
    Header h;
    std::memcpy(&h, data, sizeof(h));
    if (h.type == kHello && size >= sizeof(HelloMsg))
    {
        HelloMsg m;
        std::memcpy(&m, data, sizeof(m));
        int slot = -1;
        for (int s = 1; s < kMaxPlayers; ++s)
            if (peers_[size_t(s)].active && peers_[size_t(s)].ep == from) slot = s; // HELLO repeated
        if (slot < 0)
        {
            RejectMsg r = {};
            r.h = MakeHeader(kReject, 0);
            r.nonce = m.nonce;
            if (m.trackHash != trackHash_)
            {
                r.reason = kRejectTrack;
                SendRaw(from, &r, sizeof(r));
                LogWarn("[net] %s rejected: different track (%08X)", from.ToString().c_str(), m.trackHash);
                return;
            }
            for (int s = 1; s < std::min(kMaxPlayers, carCount_) && slot < 0; ++s)
                if (!peers_[size_t(s)].active) slot = s;
            if (slot < 0)
            {
                r.reason = kRejectFull;
                SendRaw(from, &r, sizeof(r));
                LogWarn("[net] %s rejected: session full", from.ToString().c_str());
                return;
            }
            Peer& p = peers_[size_t(slot)];
            p = Peer{};
            p.active = true;
            p.ep = from;
            p.nonce = m.nonce;
            p.lastRecv = now;
            ping_[size_t(slot)] = 0;
            history_[size_t(slot)].clear();
            joined_.push_back(slot);
            LogInfo("[net] player joined: P%d (slot %d) from %s, %d players", slot + 1, slot, from.ToString().c_str(),
                    PlayerCount());
        }
        WelcomeMsg w = {};
        w.h = MakeHeader(kWelcome, 0);
        w.nonce = m.nonce;
        w.slot = static_cast<uint8_t>(slot);
        w.maxPlayers = static_cast<uint8_t>(std::min(kMaxPlayers, carCount_));
        w.carCount = static_cast<uint8_t>(carCount_);
        w.laps = static_cast<uint8_t>(laps_);
        w.trackHash = trackHash_;
        SendRaw(from, &w, sizeof(w));
        return;
    }
    if (h.type == kState && size >= sizeof(StateMsg))
    {
        StateMsg m;
        std::memcpy(&m, data, sizeof(m));
        const int slot = m.slot;
        if (slot < 1 || slot >= kMaxPlayers || !peers_[size_t(slot)].active || !(peers_[size_t(slot)].ep == from))
            return;
        Peer& p = peers_[size_t(slot)];
        p.lastRecv = now;
        CountSeq(m.h.seq, p.lastSeq, p.seqValid);
        p.lastSendMs = m.sendTimeMs;
        p.lastSendRecv = now;
        ping_[size_t(slot)] = m.rttMs;
        m.car.slot = static_cast<uint8_t>(slot);
        m.car.flags |= kFlagHuman;
        Push(slot, m.car);
        if (!hasLatest_[size_t(slot)] || m.car.t > latest_[size_t(slot)].t)
        {
            latest_[size_t(slot)] = m.car;
            hasLatest_[size_t(slot)] = true;
        }
        return;
    }
    if (h.type == kBye && size >= sizeof(ByeMsg))
    {
        ByeMsg m;
        std::memcpy(&m, data, sizeof(m));
        if (m.slot >= 1 && m.slot < kMaxPlayers && peers_[m.slot].active && peers_[m.slot].ep == from)
            DropPeer(m.slot, "left (goodbye)");
    }
}

void Session::DropPeer(int slot, const char* why)
{
    LogInfo("[net] player P%d (slot %d) %s", slot + 1, slot, why);
    peers_[size_t(slot)] = Peer{};
    hasLatest_[size_t(slot)] = false;
    history_[size_t(slot)].clear();
    ping_[size_t(slot)] = 0;
    left_.push_back(slot);
}

void Session::HandleClient(const Endpoint& from, const uint8_t* data, size_t size, double now)
{
    if (!(from == host_)) return;
    Header h;
    std::memcpy(&h, data, sizeof(h));
    if (h.type == kWelcome && size >= sizeof(WelcomeMsg))
    {
        WelcomeMsg m;
        std::memcpy(&m, data, sizeof(m));
        if (m.nonce != nonce_ || slot_ >= 0 || m.trackHash != trackHash_ || !m.slot || m.slot >= kMaxPlayers ||
            m.carCount > kMaxSlots || m.slot >= m.carCount || m.laps == 0) return;
        slot_ = m.slot;
        carCount_ = m.carCount;
        laps_ = m.laps;
        hostLastRecv_ = now;
        LogInfo("[net] joined %s as P%d (slot %d): %d cars, up to %d players, %d laps, after %.0f ms",
                host_.ToString().c_str(), slot_ + 1, slot_, carCount_, m.maxPlayers, laps_,
                (now - joinStart_) * 1000.0);
        return;
    }
    if (h.type == kReject && size >= sizeof(RejectMsg))
    {
        RejectMsg m;
        std::memcpy(&m, data, sizeof(m));
        if (m.nonce != nonce_ || rejected_) return;
        rejected_ = true;
        LogError("[net] the host refused to let us join: %s",
                 m.reason == kRejectFull ? "session full" : "different track (load the same track)");
        return;
    }
    if (h.type == kSnapshot && size >= sizeof(SnapshotHead))
    {
        SnapshotHead s;
        std::memcpy(&s, data, sizeof(s));
        if (size < sizeof(SnapshotHead) + size_t(s.carCount) * sizeof(CarRecord) || slot_ < 0 ||
            s.carCount != carCount_ || s.carCount > kMaxSlots || s.phase > kRace || !std::isfinite(s.raceTime)) return;
        hostLastRecv_ = now;
        CountSeq(s.h.seq, snapSeq_, snapSeqValid_);
        const uint8_t prevPhase = phase_;
        phase_ = s.phase;
        humanMask_ = s.humanMask;
        for (int i = 0; i < 8; ++i) ping_[size_t(i)] = s.pingMs[i];
        if (s.echoTimeMs != 0)
        {
            const double sample = double(NowMs(now)) - double(s.echoTimeMs) - double(s.echoHoldMs);
            if (sample >= 0.0 && sample < 5000.0)
                rttMs_ = rttMs_ <= 0.0f ? float(sample) : rttMs_ * 0.9f + float(sample) * 0.1f;
        }
        // Clock: the host's race time when sent plus half a round trip.
        const double offsetSample = double(s.raceTime) + rttMs_ / 2000.0 - now;
        hostRaceTime_ = s.raceTime;
        if (phase_ == kLobby || !clockValid_ || prevPhase == kLobby || std::fabs(offsetSample - offset_) > 0.25)
            offset_ = offsetSample;
        else
            offset_ += (offsetSample - offset_) * 0.05;
        if (!clockValid_ || prevPhase != phase_)
            LogInfo("[net] host phase %s, race clock %.2f s, rtt %.1f ms", PhaseName(phase_), s.raceTime, rttMs_);
        clockValid_ = true;
        const CarRecord* recs = reinterpret_cast<const CarRecord*>(data + sizeof(SnapshotHead));
        for (int i = 0; i < s.carCount; ++i)
        {
            CarRecord r;
            std::memcpy(&r, recs + i, sizeof(r));
            if (r.slot != slot_) Push(r.slot, r);
            else
            {
                ownRecord_ = r;
                hasOwnRecord_ = true;
            }
        }
        return;
    }
    if (h.type == kBye)
    {
        if (!hostLost_) LogWarn("[net] the host closed the session");
        hostLost_ = true;
    }
}

double Session::HostClock(double now) const
{
    if (phase_ == kLobby) return hostRaceTime_;
    return now + offset_;
}

void Session::SendState(double now, const CarRecord& car)
{
    if (role_ != Role::Client || slot_ < 0 || hostLost_) return;
    StateMsg m = {};
    m.h = MakeHeader(kState, stateSeqOut_++);
    m.slot = static_cast<uint8_t>(slot_);
    m.rttMs = static_cast<uint16_t>(std::min(65535.0f, rttMs_ + 0.5f));
    m.sendTimeMs = NowMs(now);
    m.car = car;
    SendRaw(host_, &m, sizeof(m));
}

std::vector<int> Session::TakeJoined()
{
    std::vector<int> v;
    v.swap(joined_);
    return v;
}

std::vector<int> Session::TakeLeft()
{
    std::vector<int> v;
    v.swap(left_);
    return v;
}

int Session::PlayerCount() const
{
    int n = 1;
    for (int s = 1; s < kMaxPlayers; ++s) n += peers_[size_t(s)].active ? 1 : 0;
    return n;
}

bool Session::IsHumanSlot(int slot) const
{
    if (role_ == Role::Host) return slot == 0 || (slot > 0 && slot < kMaxPlayers && peers_[size_t(slot)].active);
    return slot >= 0 && slot < 16 && (humanMask_ & (1u << slot)) != 0;
}

bool Session::LatestRecord(int slot, CarRecord& out) const
{
    if (slot < 0 || slot >= kMaxSlots || !hasLatest_[size_t(slot)]) return false;
    out = latest_[size_t(slot)];
    return true;
}

void Session::SendSnapshots(double now, uint8_t phase, float raceTime, const std::vector<CarRecord>& cars)
{
    if (role_ != Role::Host) return;
    const size_t n = std::min<size_t>(cars.size(), kMaxSlots);
    std::vector<uint8_t> buf(sizeof(SnapshotHead) + n * sizeof(CarRecord));
    SnapshotHead s = {};
    s.h = MakeHeader(kSnapshot, snapshotSeqOut_++);
    s.phase = phase;
    s.carCount = static_cast<uint8_t>(n);
    s.humanMask = 1;
    for (int k = 1; k < kMaxPlayers; ++k)
        if (peers_[size_t(k)].active) s.humanMask |= uint16_t(1u << k);
    s.raceTime = raceTime;
    for (int i = 0; i < 8; ++i) s.pingMs[i] = ping_[size_t(i)];
    if (n > 0) std::memcpy(buf.data() + sizeof(SnapshotHead), cars.data(), n * sizeof(CarRecord));
    for (int k = 1; k < kMaxPlayers; ++k)
    {
        const Peer& p = peers_[size_t(k)];
        if (!p.active) continue;
        s.echoTimeMs = p.lastSendMs;
        s.echoHoldMs = static_cast<uint16_t>(std::min(60000.0, (now - p.lastSendRecv) * 1000.0));
        std::memcpy(buf.data(), &s, sizeof(s));
        SendRaw(p.ep, buf.data(), buf.size());
    }
}

void Session::LogStats(double now, double period)
{
    if (role_ == Role::None || statsStart_ < 0.0 || now - statsStart_ < period) return;
    if (role_ == Role::Host && PlayerCount() == 1 && txPackets_ == 0 && rxPackets_ == 0)
    {
        statsStart_ = now; // nobody yet: nothing to report
        return;
    }
    const double el = now - statsStart_;
    char extra[256] = {};
    if (role_ == Role::Host)
    {
        size_t len = 0;
        for (int s = 1; s < kMaxPlayers; ++s)
            if (peers_[size_t(s)].active && len < sizeof(extra) - 32)
                len += size_t(snprintf(extra + len, sizeof(extra) - len, " P%d rtt %u ms", s + 1, unsigned(ping_[size_t(s)])));
        LogInfo("[net] host: %d players | tx %.1f pkt/s %.2f KB/s | rx %.1f pkt/s %.2f KB/s | lost %u%s%s",
                PlayerCount(), txPackets_ / el, txBytes_ / el / 1024.0, rxPackets_ / el, rxBytes_ / el / 1024.0, lost_,
                simDropped_ ? " (sim dropped some)" : "", extra);
    }
    else
    {
        LogInfo("[net] client P%d: %s, clock %.2f s | tx %.1f pkt/s %.2f KB/s | rx %.1f pkt/s %.2f KB/s | lost %u | rtt %.1f ms%s",
                slot_ + 1, hostLost_ ? "host lost" : PhaseName(phase_), HostClock(now), txPackets_ / el,
                txBytes_ / el / 1024.0, rxPackets_ / el, rxBytes_ / el / 1024.0, lost_, rttMs_,
                simDropped_ ? " (sim dropped some)" : "");
    }
    statsStart_ = now;
    txPackets_ = rxPackets_ = txBytes_ = rxBytes_ = lost_ = simDropped_ = 0;
}
} // namespace net

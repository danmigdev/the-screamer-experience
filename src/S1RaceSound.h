#pragma once

// Device-independent race voices. Source indices refer to the user's sound tables.
// Steady sources keep a phase per car or animation across changes of camera and pitch.
#include "Contacts.h"
#include "S1Sound.h"
#include "S1Speech.h"

namespace s1audio
{
enum Row : size_t
{
    Skid = 0, Crash = 1, Rival = 2, Motor = 3, Wall = 4, Prop = 5, Tunnel = 7, Gate = 9,
    Jet = 10, JetTunnel = 11
};
struct Sample
{
    S1SoundRow row;
    std::vector<float> pcm;
    Call line = Call::None;
};

struct Source
{
    DirectX::XMFLOAT3 position{}, velocity{};
};

struct Car : Source
{
    bool active = false, tunnel = false, jet = false;
    float slip = 0;
    size_t model = 0;
    float load = 0, damage = 0;
    bool disabled = false;
};

struct Ambient : Source
{
    size_t sample = 0;
};

struct Frame
{
    Source listener;
    DirectX::XMFLOAT3 right{};
    std::vector<Car> cars;
    std::vector<Ambient> scenery;
    size_t driver = SIZE_MAX; // no local driver in the attract race or a replay
    float rpm = 0;
    unsigned props = 0, gates = 0;
    bool enhanced = false, interior = false, trackside = false, resultOnly = false;
    SpeechFrame speech;
};

struct Animation
{
    size_t sample = 0, moving = SIZE_MAX;
    DirectX::XMFLOAT3 fixed{};
};

// Only the classic driver reports car impacts separately. Its wall and lamp events
// are already in the ordinary effects list.
void CollectImpacts(const std::vector<ContactEvent>& effects, const std::vector<ContactEvent>& classic,
                    std::vector<ContactEvent>& result);

// Match moving rows to the renderer's order, stationary rows to their spline's first node.
bool ReadAnimations(const std::string& table, const std::vector<uint8_t>& paths, size_t sampleCount,
                    std::vector<Animation>& result);

class Mixer
{
public:
    explicit Mixer(int rate = 48000) : rate_(rate) {}
    void Load(std::vector<Sample> samples);
    void Update(const Frame& frame, const std::vector<ContactEvent>& contacts);
    void Mix(float* lr, size_t frames, float volume);
    void Reset();
    bool SpeechPending() const { return speech_.sample != SIZE_MAX || commentary_.Pending(); }

private:
    struct Voice
    {
        size_t sample = SIZE_MAX;
        double phase = 0, step = 0;
        float left = 0, right = 0;
    };
    struct Layer
    {
        Voice target;
        float left = 0, right = 0, low = 0, filter = 1, roughness = 0;
        double step = 0;
    };
    void Engine(const Frame& frame, size_t car, float gain, float pitch, float pan);
    void RenderLayer(Layer& layer, float* lr, size_t frames, float volume);
    void Speak(float* lr, size_t frames, float volume);
    struct Impact
    {
        uint32_t first, second;
        int hold;
    };
    bool Has(size_t row) const;
    void Set(Voice& voice, size_t row, float gain, float pitch, float pan);
    void Play(size_t row, float gain, float pan);
    bool Render(Voice& voice, bool loop, float* lr, size_t frames, float volume);
    int rate_;
    std::vector<Sample> samples_;
    std::vector<Voice> loops_, cues_;
    std::vector<std::array<Layer, 5>> layers_;
    Commentary commentary_;
    Voice speech_;
    size_t gap_ = 0;
    std::array<std::vector<size_t>, size_t(Call::Count)> takes_;
    std::array<size_t, size_t(Call::Count)> choice_{};
    std::vector<Impact> impacts_;
};
} // namespace s1audio

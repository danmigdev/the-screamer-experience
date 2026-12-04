#include "S1Attract.h"

#include "ClassicCamera.h"
#include "Common.h"
#include "Json.h"

#include <algorithm>
#include <cmath>

using namespace DirectX;
using namespace s1attract;

namespace
{
constexpr const char* kFormat = "tse-s1-cameras";
constexpr int kVersion = 1;
constexpr size_t kMaxPosts = 256;
constexpr float kMaxCoordinate = 20000.0f; // m

XMFLOAT3 Add(const XMFLOAT3& a, const XMFLOAT3& b) { return XMFLOAT3(a.x + b.x, a.y + b.y, a.z + b.z); }
XMFLOAT3 Sub(const XMFLOAT3& a, const XMFLOAT3& b) { return XMFLOAT3(a.x - b.x, a.y - b.y, a.z - b.z); }
XMFLOAT3 Scale(const XMFLOAT3& a, float k) { return XMFLOAT3(a.x * k, a.y * k, a.z * k); }
float Length(const XMFLOAT3& a) { return std::sqrt(a.x * a.x + a.y * a.y + a.z * a.z); }
float PlanDistance(const XMFLOAT3& a, const XMFLOAT3& b) { return std::hypot(a.x - b.x, a.z - b.z); }
XMFLOAT3 Cross(const XMFLOAT3& a, const XMFLOAT3& b)
{
    return XMFLOAT3(a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x);
}
XMFLOAT3 Normalized(const XMFLOAT3& a, const XMFLOAT3& fallback)
{
    const float l = Length(a);
    return l > 1e-6f ? Scale(a, 1.0f / l) : fallback;
}

bool ReadPosts(const Json& list, bool required, std::vector<S1CameraPost>& out, const char* what, std::string& error)
{
    out.clear();
    if (!list.IsArray() || (required && list.Size() == 0) || list.Size() > kMaxPosts)
    {
        error = std::string("the ") + what + " posts are missing or out of range";
        return false;
    }
    for (const Json& p : list.Items())
    {
        S1CameraPost post;
        post.id = p["id"].Int(-1);
        const double v[3] = {p["x"].Number(1e30), p["y"].Number(1e30), p["z"].Number(1e30)};
        const int code = p["close_in"].Int(-1);
        if (post.id < 0 || !p["x"].IsNumber() || !p["y"].IsNumber() || !p["z"].IsNumber() ||
            !(code == 0 || code == 1 || code == 2 || code == 4))
        {
            error = std::string("a ") + what + " post has no number, place or close-in code";
            return false;
        }
        for (double c : v)
            if (!std::isfinite(c) || std::fabs(c) > kMaxCoordinate)
            {
                error = std::string("a ") + what + " post lies outside the track's range";
                return false;
            }
        post.pos = XMFLOAT3(float(v[0]), float(v[1]), float(v[2]));
        post.closeIn = static_cast<S1CloseIn>(code);
        out.push_back(post);
    }
    return true;
}
} // namespace

const char* S1CloseInName(S1CloseIn c)
{
    switch (c)
    {
    case S1CloseIn::Never: return "never";
    case S1CloseIn::Always: return "always";
    case S1CloseIn::Receding: return "receding";
    case S1CloseIn::Approaching: return "approaching";
    }
    return "?";
}

std::string S1CameraPosts::Summary() const
{
    int codes[5] = {};
    for (const S1CameraPost& p : attract) ++codes[std::clamp(int(p.closeIn), 0, 4)];
    char buf[200];
    std::snprintf(buf, sizeof(buf), "%s: %zu attract posts (close in never %d, always %d, receding %d, approaching %d), %zu replay posts",
                  track.c_str(), attract.size(), codes[0], codes[1], codes[2], codes[4], replay.size());
    return buf;
}

bool LoadS1CameraPosts(const std::wstring& path, S1CameraPosts& out, std::string& error)
{
    out = S1CameraPosts();
    Json j;
    std::string err;
    if (!Json::ReadFile(path, j, &err))
    {
        error = WideToUtf8(path) + ": " + err;
        return false;
    }
    if (j["format"].String() != kFormat || !j["version"].IsNumber() || j["version"].Int() != kVersion)
    {
        error = WideToUtf8(path) + ": not a version 1 S1 camera file (tools/s1_cameras.py)";
        return false;
    }
    const std::string track = j["track"].String();
    const bool named = track.size() >= 4 && track.compare(0, 3, "MAP") == 0 && track[3] >= '1' && track[3] <= '6' &&
                       (track.size() == 4 || (track.size() == 5 && track[4] == 'I'));
    if (!named)
    {
        error = WideToUtf8(path) + ": unknown track '" + track + "'";
        return false;
    }
    out.track = track;
    if (!ReadPosts(j["attract"], true, out.attract, "attract", error) || !ReadPosts(j["replay"], false, out.replay, "replay", error))
    {
        error = WideToUtf8(path) + ": " + error;
        out = S1CameraPosts();
        return false;
    }
    return true;
}

CameraState S1AttractShot::Camera() const
{
    // The camera looks at the car's road point; the engine's projection is centred, so it looks AxisRaise() above
    // it: the point then sits on the original's optical axis, 65 % down the screen, with the same focal length.
    const XMFLOAT3 fwd = Normalized(Sub(target, eye), XMFLOAT3(0.0f, 0.0f, 1.0f));
    const XMFLOAT3 right = Normalized(Cross(XMFLOAT3(0.0f, 1.0f, 0.0f), fwd), XMFLOAT3(1.0f, 0.0f, 0.0f));
    const XMFLOAT3 up = Cross(fwd, right);
    const float a = ClassicChaseCamera::AxisRaise(), ca = std::cos(a), sa = std::sin(a);
    const XMFLOAT3 view = Add(Scale(fwd, ca), Scale(up, sa));
    CameraState c = {};
    c.eye = eye;
    c.target = Add(eye, Scale(view, 10.0f));
    c.up = Add(Scale(up, ca), Scale(fwd, -sa));
    c.fovY = ClassicChaseCamera::FovY();
    return c;
}

void S1AttractDirector::Reset(const std::vector<S1CameraPost>& posts, size_t cars)
{
    posts_ = posts;
    cams_.assign(cars, CarCam());
    lastPos_.clear();
    chosen_ = shown_ = 0;
    nextChange_ = kFirstChange;
    chosenAt_ = 0.0;
    lastT_ = -1.0;
    offset_ = XMFLOAT3(0.0f, 0.0f, 0.0f);
    started_ = false;
    shot_ = S1AttractShot();
    stats_ = Stats();
}

const S1AttractShot& S1AttractDirector::Update(double t, const std::vector<S1AttractCar>& cars)
{
    if (!Ready() || cars.size() < cams_.size()) return shot_;
    const double dt = lastT_ < 0.0 ? 0.0 : std::max(0.0, t - lastT_);
    lastT_ = t;
    const bool first = lastPos_.size() != cams_.size();

    // Each car's own camera: the post nearest to it in plan; on it, or closing in on the car by the post's code.
    for (size_t k = 0; k < cams_.size(); ++k)
    {
        CarCam& c = cams_[k];
        const XMFLOAT3& p = cars[k].pos;
        int best = 0;
        float bestD = PlanDistance(p, posts_[0].pos);
        for (size_t i = 1; i < posts_.size(); ++i)
        {
            const float d = PlanDistance(p, posts_[i].pos);
            if (d < bestD)
            {
                best = int(i);
                bestD = d;
            }
        }
        const bool wasCloseIn = c.closeIn;
        c.cut = c.post >= 0 && best != c.post;
        // Moving away or nearer: the distance to the post against last frame's place (a new post: last frame's
        // place measured to it).
        const float before = c.post == best && c.lastDist >= 0.0f ? c.lastDist
                           : first ? bestD : PlanDistance(lastPos_[k], posts_[size_t(best)].pos);
        if (bestD > before + 1e-5f) c.receding = true;
        else if (bestD < before - 1e-5f) c.receding = false;
        c.post = best;
        c.lastDist = bestD;
        const S1CameraPost& post = posts_[size_t(best)];
        c.closeIn = post.closeIn == S1CloseIn::Always || (post.closeIn == S1CloseIn::Receding && c.receding) ||
                    (post.closeIn == S1CloseIn::Approaching && !c.receding && !first);
        c.closeInChanged = !c.cut && !first && c.closeIn != wasCloseIn;
        c.point = post.pos;
        if (c.closeIn)
        {
            const XMFLOAT3 lead = Add(p, Scale(cars[k].vel, kCloseInLead));
            const XMFLOAT3 toPost = Sub(post.pos, lead);
            const float d = Length(toPost);
            if (d > kCloseIn) c.point = Add(lead, Scale(toPost, kCloseIn / d));
        }
    }
    lastPos_.resize(cams_.size());
    for (size_t k = 0; k < cams_.size(); ++k) lastPos_[k] = cars[k].pos;

    // Every 10.02 s the next filmed car (grid order) whose camera stands at another post than the current car's.
    const size_t filmed = std::min(kFilmedCars, cams_.size());
    while (t >= nextChange_)
    {
        nextChange_ += kChangePeriod;
        for (size_t i = 1; i < filmed; ++i)
        {
            const size_t k = (chosen_ + i) % filmed;
            if (cams_[k].post != cams_[chosen_].post)
            {
                chosen_ = k;
                chosenAt_ = t;
                ++stats_.choices;
                break;
            }
        }
    }

    // The picture stays on the previous car until a cut is due: its camera's or the new car's.
    S1AttractShot s;
    s.why = "";
    bool cut = !started_;
    if (!started_) s.why = "start";
    started_ = true;
    if (shown_ != chosen_ && (cams_[shown_].cut || cams_[chosen_].cut || t - chosenAt_ >= kHandoffLimit))
    {
        stats_.longestHandoff = std::max(stats_.longestHandoff, t - chosenAt_);
        shown_ = chosen_;
        cut = true;
        s.why = "car";
        ++stats_.carCuts;
    }
    const CarCam& c = cams_[shown_];
    if (!cut && c.cut)
    {
        cut = true;
        s.why = "post";
        ++stats_.postCuts;
    }
    const XMFLOAT3 lastEye = shot_.eye;
    if (cut)
    {
        offset_ = XMFLOAT3(0.0f, 0.0f, 0.0f);
        ++stats_.cuts;
    }
    else if (c.closeInChanged)
    {
        // A close-in starts or stops at the same post: the camera's place jumps, the picture flies across.
        offset_ = Sub(lastEye, c.point);
        ++stats_.flyAcross;
    }
    else if (Length(offset_) > 0.0f)
    {
        offset_ = Scale(offset_, std::pow(kFlyBase, float(50.0 * dt)));
        if (Length(offset_) < kFlyEnd) offset_ = XMFLOAT3(0.0f, 0.0f, 0.0f);
    }
    s.car = shown_;
    s.post = c.post;
    s.closeIn = c.closeIn;
    s.cut = cut;
    s.flying = Length(offset_) > 0.0f;
    s.eye = Add(c.point, offset_);
    s.target = cars[shown_].pos;
    shot_ = s;
    return shot_;
}

// ---- The end camera (S1-072 increment 5a) -----------------------------------------------------------------------

void S1EndCamera::Reset(const std::vector<S1CameraPost>& replayPosts)
{
    posts_ = replayPosts;
    started_ = false;
    offset_ = XMFLOAT3(0.0f, 0.0f, 0.0f);
    post_ = -1;
    cuts_ = 0;
    shot_ = S1AttractShot();
}

XMFLOAT3 S1EndCamera::PlaceFor(const XMFLOAT3& car, int* post) const
{
    if (posts_.empty())
    {
        if (post) *post = -1;
        return car;
    }
    int best = 0;
    float bestD = PlanDistance(car, posts_[0].pos);
    for (size_t i = 1; i < posts_.size(); ++i)
    {
        const float d = PlanDistance(car, posts_[i].pos);
        if (d < bestD)
        {
            best = int(i);
            bestD = d;
        }
    }
    if (post) *post = best;
    const XMFLOAT3 toPost = Sub(posts_[size_t(best)].pos, car);
    const float d = Length(toPost);
    return d > s1end::kEndReach ? Add(car, Scale(toPost, s1end::kEndReach / d)) : posts_[size_t(best)].pos;
}

void S1EndCamera::Begin(const XMFLOAT3& eye)
{
    started_ = true;
    startEye_ = eye;
    post_ = -1;
}

void S1ReplayCamera::Reset(const std::vector<S1CameraPost>& replayPosts)
{
    place_.Reset(replayPosts);
    post_ = -1;
    cuts_ = 0;
    shot_ = S1AttractShot();
}

const S1AttractShot& S1ReplayCamera::Update(const XMFLOAT3& car, bool start)
{
    int post = -1;
    S1AttractShot s;
    s.eye = place_.PlaceFor(car, &post);
    s.target = car;
    s.post = post;
    s.why = "";
    if (start || post_ < 0)
    {
        s.cut = true;
        s.why = "start";
    }
    else if (post != post_)
    {
        s.cut = true;
        s.why = "post";
        ++cuts_;
    }
    post_ = post;
    shot_ = s;
    return shot_;
}

const S1AttractShot& S1EndCamera::Update(double dt, const XMFLOAT3& car)
{
    if (!started_ || posts_.empty()) return shot_;
    int post = -1;
    const XMFLOAT3 place = PlaceFor(car, &post);
    S1AttractShot s;
    s.why = "";
    if (post_ < 0)
    {
        // The first frame: from the picture's camera, flying across (no cut; measured: one step of the fly already on the
        // frame after the race is over).
        offset_ = Sub(startEye_, place);
        s.why = "start";
    }
    if (post_ >= 0 && post != post_)
    {
        offset_ = XMFLOAT3(0.0f, 0.0f, 0.0f);
        s.cut = true;
        s.why = "post";
        ++cuts_;
    }
    else if (Length(offset_) > 0.0f)
    {
        offset_ = Scale(offset_, std::pow(kFlyBase, float(50.0 * std::max(0.0, dt))));
        if (Length(offset_) < s1end::kArrive) offset_ = XMFLOAT3(0.0f, 0.0f, 0.0f); // arrived (measured, increment 5b)
    }
    post_ = post;
    s.post = post;
    s.flying = Length(offset_) > 0.0f;
    s.eye = Add(place, offset_);
    s.target = car;
    shot_ = s;
    return shot_;
}

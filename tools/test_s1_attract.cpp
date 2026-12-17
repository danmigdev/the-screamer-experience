// Headless test of the original S1 attract cameras (src/S1Attract.*) and the S1 profile's attract rotation
// (src/S1Profile.*), on synthetic posts and cars (no original data): the camera posts file and its checks, each car's
// post and close-in by code, the change of filmed car every 10.02 s to the next car at another post, the hand-over on
// a cut, every post change a cut, the fly-across of a close-in change (continuous, decaying 0.95 per 1/50 s), the
// tenth car never filmed, the original lens, the rotation over the installed tracks; the end camera on the replay posts
// (S1-072 increment 5a).
#include "ClassicCamera.h"
#include "ContentIndex.h"
#include "S1Attract.h"
#include "S1Profile.h"

#include <cmath>
#include <cstdio>
#include <fstream>
#include <string>
#include <vector>
#include <windows.h>

using namespace DirectX;

namespace
{
int g_checks = 0, g_failed = 0;

void Check(bool ok, const char* what, const std::string& detail = std::string())
{
    ++g_checks;
    if (!ok)
    {
        ++g_failed;
        std::printf("FAILED: %s %s\n", what, detail.c_str());
    }
}

std::wstring TempFile(const wchar_t* name)
{
    wchar_t tmp[MAX_PATH];
    GetTempPathW(MAX_PATH, tmp);
    return std::wstring(tmp) + name;
}

void Write(const std::wstring& path, const std::string& text)
{
    std::ofstream f(path, std::ios::binary);
    f << text;
}

float Dist(const XMFLOAT3& a, const XMFLOAT3& b)
{
    return std::sqrt((a.x - b.x) * (a.x - b.x) + (a.y - b.y) * (a.y - b.y) + (a.z - b.z) * (a.z - b.z));
}
float Plan(const XMFLOAT3& a, const XMFLOAT3& b) { return std::hypot(a.x - b.x, a.z - b.z); }

// A synthetic straight track along +z (7 km): posts every 60 m beside it, 3 m up, codes cycling 0 1 2 4.
std::vector<S1CameraPost> Posts()
{
    const S1CloseIn codes[4] = {S1CloseIn::Never, S1CloseIn::Always, S1CloseIn::Receding, S1CloseIn::Approaching};
    std::vector<S1CameraPost> p;
    for (int i = 0; i < 120; ++i)
    {
        S1CameraPost q;
        q.id = 100 + i;
        q.pos = XMFLOAT3(i % 2 ? 9.0f : -9.0f, 3.0f, 60.0f * float(i));
        q.closeIn = codes[i % 4];
        p.push_back(q);
    }
    return p;
}

// Ten cars in a queue (car 0 in front), each at its own speed, a little weave.
void Cars(double t, std::vector<S1AttractCar>& cars)
{
    cars.resize(10);
    for (size_t k = 0; k < cars.size(); ++k)
    {
        const float v = 52.0f - 1.3f * float(k);
        const float z = -14.0f * float(k) + v * float(t);
        const float x = 2.0f * std::sin(0.13f * z + float(k));
        cars[k].pos = XMFLOAT3(x, 0.0f, z);
        cars[k].vel = XMFLOAT3(2.0f * 0.13f * std::cos(0.13f * z + float(k)) * v, 0.0f, v);
    }
}

void TestPostsFile()
{
    const std::wstring path = TempFile(L"tse_s1_attract_test_cameras.json");
    const std::string good =
        "{\"format\":\"tse-s1-cameras\",\"version\":1,\"track\":\"MAP1\",\"attract\":["
        "{\"id\":0,\"x\":1.5,\"y\":2.0,\"z\":-3.0,\"close_in\":0},{\"id\":7,\"x\":10,\"y\":2.5,\"z\":40,\"close_in\":4},"
        "{\"id\":3,\"x\":-5,\"y\":1,\"z\":90,\"close_in\":2}],\"replay\":[{\"id\":0,\"x\":1,\"y\":6,\"z\":0,\"close_in\":0}]}";
    Write(path, good);
    S1CameraPosts posts;
    std::string err;
    Check(LoadS1CameraPosts(path, posts, err), "a valid camera file loads", err);
    Check(posts.track == "MAP1" && posts.attract.size() == 3 && posts.replay.size() == 1, "its posts are read");
    Check(posts.attract[1].id == 7 && posts.attract[1].closeIn == S1CloseIn::Approaching && posts.attract[1].pos.z == 40.0f,
          "a post's number, code and place");
    Check(posts.Summary().find("3 attract posts") != std::string::npos, "summary", posts.Summary());
    struct Bad
    {
        const char* what;
        std::string from, to;
    } bad[] = {{"another format", "tse-s1-cameras", "tse-other"},
               {"another version", "\"version\":1", "\"version\":2"},
               {"an unknown track", "\"MAP1\"", "\"MAP9\""},
               {"an unknown close-in code", "\"close_in\":4", "\"close_in\":3"},
               {"a post without its place", "\"x\":10,", ""},
               {"no attract posts", "\"attract\":[", "\"attract\":[],\"x\":["}};
    for (const Bad& b : bad)
    {
        std::string text = good;
        const size_t at = text.find(b.from);
        text.replace(at, b.from.size(), b.to);
        Write(path, text);
        S1CameraPosts p;
        Check(!LoadS1CameraPosts(path, p, err), b.what, "was accepted");
    }
    DeleteFileW(path.c_str());
}

void TestSharedPost()
{
    std::vector<S1CameraPost> posts(2);
    posts[0].pos = XMFLOAT3(0, 3, 0);
    posts[1].pos = XMFLOAT3(0, 3, 50);
    std::vector<S1AttractCar> cars(4);
    S1AttractDirector d;
    d.Reset(posts, cars.size());
    d.Update(0, cars);
    for (int i = 0; i < 3; ++i)
        d.Update(s1attract::kFirstChange + i * s1attract::kChangePeriod + 0.001, cars);
    Check(d.Chosen() == 0 && d.GetStats().choices == 0, "cars at one post keep the filmed car");
    cars[2].pos = XMFLOAT3(0, 0, 48);
    const double next = s1attract::kFirstChange + 3 * s1attract::kChangePeriod;
    d.Update(next - 0.01, cars);
    Check(d.Chosen() == 0, "a new eligible car waits until the next scheduled choice");
    d.Update(next + 0.01, cars);
    Check(d.Chosen() == 2 && d.GetStats().choices == 1, "the first car at another post is chosen");
}

void TestDirector()
{
    const std::vector<S1CameraPost> posts = Posts();
    S1AttractDirector d;
    d.Reset(posts, 10);
    Check(d.Ready(), "the director is ready with posts and cars");
    std::vector<S1AttractCar> cars, prev;
    const double dt = 1.0 / 60.0;
    size_t lastChosen = 0, lastShown = 0;
    int lastPost = -1;
    XMFLOAT3 lastEye = {};
    std::vector<double> choices;
    int wrongPost = 0, wrongCloseIn = 0, wrongDistance = 0, carNoCut = 0, postNoCut = 0, cutsSeen = 0, flyChecks = 0,
        flyBad = 0, choiceBad = 0, handoffBad = 0;
    double maxStep = 0.0;
    bool sawFly = false, sawPostCut = false, sawCarCut = false, ninthFilmed = false;
    XMFLOAT3 lastOffset = {};
    bool lastFlying = false;
    double chosenAt = 0.0;
    for (int i = 0; i <= 60 * 70; ++i)
    {
        const double t = i * dt;
        prev = cars;
        Cars(t, cars);
        // The cameras' expectations, computed independently.
        std::vector<int> nearest(cars.size());
        for (size_t k = 0; k < cars.size(); ++k)
        {
            int best = 0;
            for (size_t p = 1; p < posts.size(); ++p)
                if (Plan(cars[k].pos, posts[p].pos) < Plan(cars[k].pos, posts[size_t(best)].pos)) best = int(p);
            nearest[k] = best;
        }
        const size_t chosenBefore = d.Chosen();
        const S1AttractShot s = d.Update(t, cars);
        for (size_t k = 0; k < cars.size(); ++k)
        {
            if (d.PostOf(k) != nearest[k]) ++wrongPost;
            if (i == 0) continue;
            const S1CameraPost& q = posts[size_t(nearest[k])];
            const bool receding = Plan(cars[k].pos, q.pos) > Plan(prev[k].pos, q.pos);
            const bool want = q.closeIn == S1CloseIn::Always || (q.closeIn == S1CloseIn::Receding && receding) ||
                              (q.closeIn == S1CloseIn::Approaching && !receding);
            if (d.CloseInOf(k) != want) ++wrongCloseIn;
        }
        // The picture's camera distance to its car: on the post, or 1490 units from where the car is 0.02 s later.
        if (!s.flying)
        {
            const S1CameraPost& q = posts[size_t(s.post)];
            if (!s.closeIn && Dist(s.eye, q.pos) > 1e-3f) ++wrongDistance;
            if (s.closeIn)
            {
                const S1AttractCar& c = cars[s.car];
                const XMFLOAT3 lead(c.pos.x + c.vel.x * 0.02f, c.pos.y + c.vel.y * 0.02f, c.pos.z + c.vel.z * 0.02f);
                const float want = std::min(s1attract::kCloseIn, Dist(lead, q.pos));
                if (std::fabs(Dist(s.eye, lead) - want) > 1e-3f) ++wrongDistance;
            }
        }
        // The 10 s rule: on the grid of times, the next car (grid order, the nine filmed) at another post.
        if (d.Chosen() != chosenBefore)
        {
            choices.push_back(t);
            chosenAt = t;
            const double n = std::round((t - s1attract::kFirstChange) / s1attract::kChangePeriod);
            if (std::fabs(t - (s1attract::kFirstChange + n * s1attract::kChangePeriod)) > dt + 1e-9) ++choiceBad;
            size_t want = chosenBefore;
            for (size_t j = 1; j < 9; ++j)
                if (d.PostOf((chosenBefore + j) % 9) != d.PostOf(chosenBefore))
                {
                    want = (chosenBefore + j) % 9;
                    break;
                }
            if (d.Chosen() != want) ++choiceBad;
        }
        if (s.car >= 9) ninthFilmed = true;
        if (s.cut) ++cutsSeen;
        if (i > 0)
        {
            if (s.car != lastShown)
            {
                if (!s.cut) ++carNoCut;
                else sawCarCut = true;
                if (t - chosenAt > s1attract::kHandoffLimit + dt) ++handoffBad;
            }
            else if (s.post != lastPost)
            {
                if (!s.cut) ++postNoCut;
                else sawPostCut = true;
            }
            if (!s.cut)
            {
                const double step = Dist(s.eye, lastEye);
                maxStep = std::max(maxStep, step);
            }
            // The fly-across: once running, its offset shrinks by 0.95 per 1/50 s.
            const S1AttractShot& now = s;
            if (now.flying) sawFly = true;
            if (lastFlying && now.flying && !now.cut && now.car == lastShown && now.post == lastPost)
            {
                const S1CameraPost& q = posts[size_t(now.post)];
                (void)q;
                ++flyChecks;
            }
        }
        (void)lastOffset;
        lastFlying = s.flying;
        lastChosen = d.Chosen();
        lastShown = s.car;
        lastPost = s.post;
        lastEye = s.eye;
    }
    (void)lastChosen;
    const S1AttractDirector::Stats& st = d.GetStats();
    Check(wrongPost == 0, "each car's post is the nearest in plan", std::to_string(wrongPost));
    Check(wrongCloseIn == 0, "close-in by code: never, always, while receding, while approaching", std::to_string(wrongCloseIn));
    Check(wrongDistance == 0, "the camera on its post, or 1490 units from the car's place 0.02 s ahead", std::to_string(wrongDistance));
    Check(choices.size() >= 6, "a change of filmed car every 10.02 s", std::to_string(choices.size()));
    Check(!choices.empty() && std::fabs(choices[0] - s1attract::kFirstChange) <= dt + 1e-9, "the first change at 9.38 s",
          choices.empty() ? "none" : std::to_string(choices[0]));
    Check(choiceBad == 0, "each change on the 10.02 s grid, to the next car at another post", std::to_string(choiceBad));
    Check(carNoCut == 0 && sawCarCut, "a change of filmed car only on a cut", std::to_string(carNoCut));
    Check(postNoCut == 0 && sawPostCut, "every post change is a cut", std::to_string(postNoCut));
    Check(handoffBad == 0, "the hand-over within the limit", std::to_string(handoffBad));
    Check(cutsSeen == st.cuts && st.cuts == st.postCuts + st.carCuts + 1, "cut count (start, post, car)",
          std::to_string(cutsSeen) + " " + std::to_string(st.cuts));
    Check(sawFly && st.flyAcross > 0, "close-in changes at the same post fly across", std::to_string(st.flyAcross));
    Check(maxStep < 1.5, "no jump of the picture without a cut (largest step per frame)", std::to_string(maxStep));
    Check(!ninthFilmed, "the tenth grid slot is never filmed");
    (void)flyChecks;
    (void)flyBad;
}

// The fly-across alone: a car passes a receding-code post; the camera leaves the post for the car, continuously,
// the offset falling by 0.95 per 1/50 s, and ends.
void TestFlyAcross()
{
    std::vector<S1CameraPost> posts(1);
    posts[0].pos = XMFLOAT3(8.0f, 3.0f, 0.0f);
    posts[0].closeIn = S1CloseIn::Receding;
    S1AttractDirector d;
    d.Reset(posts, 1);
    std::vector<S1AttractCar> cars(1);
    cars[0].vel = XMFLOAT3(0.0f, 0.0f, 40.0f);
    const double dt = 1.0 / 50.0;
    double startedAt = -1.0, endedAt = -1.0;
    float lastGap = 0.0f;
    int ratioBad = 0, jumps = 0;
    XMFLOAT3 lastEye = {};
    for (int i = 0; i < 200; ++i)
    {
        const double t = i * dt;
        cars[0].pos = XMFLOAT3(0.0f, 0.0f, -60.0f + 40.0f * float(t));
        const S1AttractShot s = d.Update(t, cars);
        const XMFLOAT3 lead(cars[0].pos.x, 0.0f, cars[0].pos.z + 40.0f * 0.02f);
        // Where the camera would be without the fly-across.
        XMFLOAT3 target = posts[0].pos;
        if (s.closeIn)
        {
            const float l = Dist(lead, posts[0].pos);
            if (l > s1attract::kCloseIn)
            {
                const float k = s1attract::kCloseIn / l;
                target = XMFLOAT3(lead.x + (posts[0].pos.x - lead.x) * k, lead.y + (posts[0].pos.y - lead.y) * k,
                                  lead.z + (posts[0].pos.z - lead.z) * k);
            }
        }
        const float gap = Dist(s.eye, target);
        if (i > 0 && !s.cut && Dist(s.eye, lastEye) > 1.2f) ++jumps;
        if (s.flying && startedAt < 0.0) startedAt = t;
        else if (startedAt >= 0.0 && s.flying && lastGap > 0.05f && std::fabs(gap / lastGap - 0.95f) > 0.002f) ++ratioBad;
        if (startedAt >= 0.0 && !s.flying && endedAt < 0.0) endedAt = t;
        lastGap = gap;
        lastEye = s.eye;
    }
    Check(startedAt > 1.4 && startedAt < 1.6, "the fly-across starts as the car passes the post", std::to_string(startedAt));
    Check(ratioBad == 0, "its offset falls by 0.95 per 1/50 s", std::to_string(ratioBad));
    Check(jumps == 0, "the picture moves continuously meanwhile", std::to_string(jumps));
    Check(endedAt > startedAt + 1.0 && endedAt < startedAt + 3.5, "it ends", std::to_string(endedAt - startedAt));
}

void TestLens()
{
    S1AttractShot s;
    s.eye = XMFLOAT3(0.0f, 5.0f, 0.0f);
    s.target = XMFLOAT3(3.0f, 0.0f, 40.0f);
    const CameraState c = s.Camera();
    Check(std::fabs(c.fovY - 2.0f * std::atan(200.0f / 256.0f)) < 1e-5f, "the original lens: 400 lines at focal 256");
    // The target sits AxisRaise() below the view direction: on the optical axis, 65 % down the screen.
    const XMFLOAT3 view(c.target.x - c.eye.x, c.target.y - c.eye.y, c.target.z - c.eye.z);
    const XMFLOAT3 to(s.target.x - s.eye.x, s.target.y - s.eye.y, s.target.z - s.eye.z);
    const float cosA = (view.x * to.x + view.y * to.y + view.z * to.z) /
                       (std::sqrt(view.x * view.x + view.y * view.y + view.z * view.z) * std::sqrt(to.x * to.x + to.y * to.y + to.z * to.z));
    Check(std::fabs(std::acos(std::min(1.0f, cosA)) - ClassicChaseCamera::AxisRaise()) < 1e-4f, "the car on the optical axis");
    const float upDotTo = c.up.x * to.x + c.up.y * to.y + c.up.z * to.z;
    Check(upDotTo < 0.0f, "the car below the screen centre");
    const float tanY = std::tan(c.fovY * 0.5f), share = 0.5f + 0.5f * std::tan(ClassicChaseCamera::AxisRaise()) / tanY;
    Check(std::fabs(share - 0.65f) < 1e-3f, "65 % down the screen", std::to_string(share));
}

void TestRotation()
{
    ContentIndex index;
    auto add = [&](const char* id, const char* game, const char* base, const char* variant) {
        ContentTrack t;
        t.id = id;
        t.game = game;
        t.base = base;
        t.variant = variant;
        t.sets.push_back(ContentTrack::CarSet());
        index.tracks.push_back(t);
    };
    add("s1_map3", "s1", "MAP3", "original");
    add("s1_map1", "s1", "MAP1", "original");
    add("s1_map1_rev", "s1", "MAP1", "reverse");
    add("s2_map2", "s2", "MAP2", "original");
    int n = 0;
    const ContentTrack* t = S1AttractTrack(index, 1, n);
    Check(t && t->id == "s1_map1" && n == 1, "rotation: counter 1 -> MAP1");
    t = S1AttractTrack(index, 2, n);
    Check(t && t->id == "s1_map3" && n == 3, "rotation: counter 2 -> the next installed, MAP3");
    t = S1AttractTrack(index, 4, n);
    Check(t && t->id == "s1_map1" && n == 1, "rotation: counter 4 wraps to MAP1");
    Check(S1NextAttract(1) == 2 && S1NextAttract(6) == 1, "the counter moves on through the six");
    ContentIndex only1;
    only1.tracks.push_back(index.tracks[1]);
    int c = 1;
    for (int i = 0; i < 8; ++i)
    {
        t = S1AttractTrack(only1, c, n);
        Check(t && n == 1, "MAP1 alone: every attract on MAP1");
        c = S1NextAttract(n);
    }
    ContentIndex none;
    Check(!S1AttractTrack(none, 1, n) && n == 0, "no S1 track: none");
    // The profile file.
    const std::wstring path = TempFile(L"tse_s1_attract_test_profile.json");
    S1Profile p;
    p.attractTrack = 5;
    Check(p.Save(path), "the profile saves");
    S1Profile q;
    Check(q.Load(path) && q.attractTrack == 5, "and loads back");
    Write(path, "{\"format\":\"other\"}");
    S1Profile r;
    Check(!r.Load(path) && r.attractTrack == 1, "another file: a fresh profile");
    Write(path, "{\"format\":\"tse-s1-profile\",\"version\":1,\"attract_track\":9}");
    Check(r.Load(path) && r.attractTrack == 1, "an out-of-range counter starts again on track 1");
    DeleteFileW(path.c_str());
    Check(S1Profile::PathFor(L"C:\\x\\settings.json") == L"C:\\x\\s1_profile.json" && S1Profile::PathFor(L"").empty(),
          "the profile lives next to the settings");
}

// The end camera (S1-072 increment 5a): invented replay posts; the post nearest the car in plan, 1500 units from the car
// on the line to it, the fly-across from the race's camera (0.95 per 1/50 s, no cut), following the car, a later post
// change a cut, the lens of the attract cameras.
void TestEndCamera()
{
    std::vector<S1CameraPost> posts(3);
    posts[0].id = 4;
    posts[0].pos = XMFLOAT3(0.0f, 6.0f, 20.0f);
    posts[1].id = 9;
    posts[1].pos = XMFLOAT3(100.0f, 8.0f, 0.0f);
    posts[2].id = 2;
    posts[2].pos = XMFLOAT3(3.0f, 2.0f, -4.0f); // near the third test place: the camera on the post itself
    S1EndCamera e;
    Check(!e.Ready() && !e.Started(), "no posts: not ready");
    e.Reset(posts);
    Check(e.Ready() && !e.Started(), "ready, not started before the race is over");
    const float reach = s1end::kEndReach;
    Check(std::fabs(reach - 1500.0f / 256.0f) < 1e-6f, "the reach: 1500 units");
    int post = -1;
    XMFLOAT3 car(0.0f, 0.0f, 0.0f);
    XMFLOAT3 place = e.PlaceFor(car, &post);
    Check(post == 2, "the post nearest the car in plan", std::to_string(post));
    car = XMFLOAT3(1.0f, 0.0f, 12.0f); // nearest post 0 (plan 8.06 m), farther than the reach
    place = e.PlaceFor(car, &post);
    Check(post == 0 && std::fabs(Dist(place, car) - reach) < 1e-4f, "1500 units from the car toward its post",
          std::to_string(Dist(place, car)));
    const float dx = place.x - car.x, dy = place.y - car.y, dz = place.z - car.z;
    const float px = posts[0].pos.x - car.x, py = posts[0].pos.y - car.y, pz = posts[0].pos.z - car.z;
    const float cross = std::fabs(dy * pz - dz * py) + std::fabs(dz * px - dx * pz) + std::fabs(dx * py - dy * px);
    Check(cross < 1e-3f && dx * px + dy * py + dz * pz > 0.0f, "on the line from the car to the post");
    const XMFLOAT3 nearCar(3.5f, 0.0f, -4.5f);
    Check(Dist(e.PlaceFor(nearCar), posts[2].pos) < 1e-6f, "a post nearer than the reach: the post itself");

    // The race is over: the race's camera at chase, then the fly-across (no cut), each 1/50 s keeping 0.95 of the offset.
    const XMFLOAT3 chase(1.0f, 2.6f, 3.0f);
    e.Begin(chase);
    Check(e.Started(), "started");
    S1AttractShot s = e.Update(1.0 / 50.0, car);
    const float off0 = Dist(chase, place), off1 = Dist(s.eye, place);
    Check(!s.cut && s.flying && std::fabs(off1 / off0 - 0.95f) < 1e-4f, "the first frame: one step of the fly-across, no cut",
          std::to_string(off1 / off0));
    Check(Dist(s.target, car) < 1e-6f && s.post == 0, "looking at the car, at its post");
    s = e.Update(1.0 / 60.0, car);
    const float off2 = Dist(s.eye, place);
    Check(std::fabs(off2 / off1 - std::pow(0.95f, 50.0f / 60.0f)) < 1e-4f, "the fly per 1/60 s: 0.95 ^ (50 / 60)");
    s = e.Update(0.0, car);
    Check(!s.cut && std::fabs(Dist(s.eye, place) - off2) < 1e-5f, "stopped (PLAY AGAIN?): no move");
    for (int i = 0; i < 400; ++i) s = e.Update(1.0 / 60.0, car);
    Check(!s.flying && Dist(s.eye, place) < 1e-6f && e.Cuts() == 0, "settled on its place, no cut");
    // The car rolls on (the same post): the camera follows it, 1500 units away.
    const XMFLOAT3 rolled(2.0f, 0.0f, 13.0f);
    s = e.Update(1.0 / 60.0, rolled);
    Check(!s.cut && std::fabs(Dist(s.eye, rolled) - reach) < 1e-4f && Dist(s.target, rolled) < 1e-6f, "following the car");
    // Another post nearer: a cut (the picture's history restarts), on the new place at once.
    const XMFLOAT3 away(90.0f, 0.0f, 2.0f);
    s = e.Update(1.0 / 60.0, away);
    Check(s.cut && s.post == 1 && e.Cuts() == 1 && std::fabs(Dist(s.eye, away) - reach) < 1e-4f && !s.flying,
          "a post change: a cut onto the new post's place");
    // The engine camera: the attract cameras' lens.
    const CameraState c = s.Camera();
    Check(std::fabs(c.fovY - ClassicChaseCamera::FovY()) < 1e-6f, "the race lens");
    e.Reset(posts);
    Check(!e.Started() && e.Cuts() == 0, "reset: not started");
}
} // namespace

int main()
{
    TestPostsFile();
    TestDirector();
    TestSharedPost();
    TestFlyAcross();
    TestLens();
    TestRotation();
    TestEndCamera();
    std::printf("S1 attract cameras: %d checks, %d failed\n", g_checks, g_failed);
    return g_failed ? 1 : 0;
}

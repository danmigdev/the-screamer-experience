#include "ProfileSession.h"

#include "Common.h"
#include "ContentIndex.h"
#include "ProfileStore.h"

#include <map>
#include <stdexcept>

namespace profiles
{
namespace
{
using Args = std::map<std::wstring, std::wstring>;

void Require(bool ok, const std::string& message)
{
    if (!ok) throw std::runtime_error(message);
}

unsigned Decimal(const std::wstring& text, unsigned limit)
{
    Require(!text.empty() && text.size() <= 10 && text.find_first_not_of(L"0123456789") == std::wstring::npos,
            "Expected an unsigned decimal number.");
    unsigned long long value = std::stoull(text);
    Require(value <= limit, "Number outside the supported range.");
    return unsigned(value);
}

Args Parse(const std::vector<std::wstring>& args)
{
    const std::set<std::wstring> flags = {L"--profile-show", L"--profile-set", L"--profile-recover",
                                          L"--player", L"--autopilot", L"--paused"};
    const std::set<std::wstring> values = {L"--content-index", L"--profile-root", L"--profile-slot", L"--profile-game",
        L"--profile-track", L"--profile-car", L"--profile-key", L"--profile-pad", L"--profile-camera",
        L"--profile-vsync", L"--profile-fullscreen", L"--sim-only", L"--music"};
    Args options;
    for (size_t i = 0; i < args.size(); ++i)
    {
        const auto& key = args[i];
        Require(!options.count(key), "Duplicate option in profile command.");
        if (flags.count(key)) options.emplace(key, L"");
        else
        {
            Require(values.count(key) && i + 1 < args.size() && !args[i + 1].empty() && args[i + 1].rfind(L"--", 0) != 0,
                    "Unsupported or incomplete profile option. See --help.");
            options.emplace(key, args[++i]);
        }
    }
    for (const auto* key : {L"--content-index", L"--profile-root", L"--profile-slot", L"--profile-game",
                            L"--profile-track", L"--profile-car"})
        Require(options.count(key) != 0, "Missing " + WideToUtf8(key) + " for explicit profile.");
    const bool race = options.count(L"--player") || options.count(L"--autopilot");
    Require(!options.count(L"--paused") || (options.count(L"--player") && !options.count(L"--autopilot")),
            "Use --paused with a manual --player session.");
    Require(!options.count(L"--music") || (race && options.at(L"--music") == L"off"),
            "Profile sessions only accept --music off during a race.");
    Require(options.count(L"--profile-set") + options.count(L"--profile-show") +
            options.count(L"--profile-recover") + size_t(race) == 1,
            "Choose --profile-show, --profile-set, --profile-recover or a local player session.");
    Require(!options.count(L"--sim-only") || (options.count(L"--autopilot") &&
            Decimal(options.at(L"--sim-only"), 86400) > 0), "Profile --sim-only requires --autopilot and positive seconds.");
    const bool edit = options.count(L"--profile-key") || options.count(L"--profile-pad") ||
                      options.count(L"--profile-camera") || options.count(L"--profile-vsync") ||
                      options.count(L"--profile-fullscreen");
    Require(edit == bool(options.count(L"--profile-set")), "Use --profile-set with one or more preference changes.");
    return options;
}

bool Identifier(const std::string& id)
{
    return !id.empty() && id.size() <= 72 &&
           id.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-.") == std::string::npos;
}

struct Selected
{
    std::wstring file;
    int model = -1;
    std::wstring drivingData;
};

Selected Select(const std::wstring& path, const std::string& game, const std::string& track, const std::string& car)
{
    Require((game == "s1" || game == "s2") && Identifier(track) && Identifier(car), "Invalid game, track or car identifier.");
#ifndef TSE_S2_SETUP
    // The standalone release base predates the installed-index verifier. Never treat a marked installation
    // as loose developer content. Integrated builds delegate verification to ContentIndex::Load below.
    const auto versions = std::filesystem::path(path).lexically_normal().parent_path().parent_path();
    Json source;
    Require(Json::ReadFile(path, source) && !source.Has("s2_install") &&
            (_wcsicmp(versions.filename().c_str(), L"versions") || _wcsicmp(versions.parent_path().filename().c_str(), L"s2-local")),
            "Missing index or unsupported installed profile content. Use a build with S2 verification.");
#endif
    ContentIndex index;
    std::string error;
    if (!index.Load(path, &error)) throw std::runtime_error("Cannot load this content index. " + error);
    const auto unique = [](const auto& items, const std::string& id) {
        return std::count_if(items.begin(), items.end(), [&](const auto& item) { return item.id == id; }) == 1;
    };
    Require(unique(index.games, game) && unique(index.tracks, track) && unique(index.cars, car),
            "Missing or ambiguous game, track or car in the content index.");
    const auto& group = *index.Game(game);
    const auto& layout = *index.Track(track);
    const auto& vehicle = *index.Car(car);
    Require(layout.game == game && vehicle.game == game &&
            std::count(group.tracks.begin(), group.tracks.end(), size_t(&layout - index.tracks.data())) == 1 &&
            std::count(group.cars.begin(), group.cars.end(), size_t(&vehicle - index.cars.data())) == 1,
            "The selected game does not list this track and car.");
    Selected result;
    for (const auto& set : layout.sets)
        for (size_t i = 0; i < set.cars.size(); ++i)
            if (set.cars[i] == car)
            {
                const int model = set.ModelAt(i);
                Require(result.file.empty() && model >= 0 && model <= 15 &&
                        (game != "s1" || model < s1car::kSpecialModel),
                        "Ambiguous or unsupported car model for this track.");
                result = {set.file, model, index.DrivingDataFor(set.file)};
            }
    Require(!result.file.empty(), "The selected track has no available set for this car.");
    return result;
}

Json Preferences(const FrontendSettings& settings)
{
    Json all, prefs = Json::MakeObject(), graphics = Json::MakeObject();
    Require(Json::Parse(settings.ToJson(), all), "Cannot serialize the selected controls.");
    graphics.Set("vsync", settings.vsync);
    graphics.Set("fullscreen", settings.fullscreen);
    prefs.Set("graphics", graphics);
    prefs.Set("controls", all["controls"]);
    return prefs;
}

void Bind(DrivingBindings& bindings, bool pad, const std::string& request)
{
    using B = DrivingBindings;
    const auto sep = request.find('=');
    Require(sep != std::string::npos, "Expected ACTION=VALUE for a control binding.");
    const auto action = request.substr(0, sep), input = request.substr(sep + 1);
    int index = 0;
    while (index < B::Count && B::names[index] != action) ++index;
    Require(index < B::Count, "Unknown driving action.");
    int code = -1;
    if (input == "default") code = pad ? B{}.pad[index] : B{}.keys[index];
    else if (pad)
    {
        for (int i = 0; i < B::PadCount; ++i)
            if (input == B::pads[i]) code = i;
    }
    else if (input.size() == 1 && ((input[0] >= 'A' && input[0] <= 'Z') || (input[0] >= '0' && input[0] <= '9')))
        code = input[0];
    Require(bindings.Assign(index, pad, code) == B::Result::Assigned, "Reserved, invalid or conflicting binding.");
}

bool On(const std::wstring& value)
{
    Require(value == L"on" || value == L"off", "Expected on or off.");
    return value == L"on";
}

void PrepareChecked(const Args& options, Session& out)
{
    const auto game = WideToUtf8(options.at(L"--profile-game"));
    const auto track = WideToUtf8(options.at(L"--profile-track"));
    const auto car = WideToUtf8(options.at(L"--profile-car"));
    const auto slot = Decimal(options.at(L"--profile-slot"), UINT_MAX);
    const auto& index = options.at(L"--content-index");
    const auto selected = Select(index, game, track, car);
    const ProfileStore::Entry entry{game, "local|" + track + "|" + car};
    ProfileStore store(options.at(L"--profile-root"), game, slot, {entry});
    using Status = ProfileStore::Status;
    Require(store.State() != Status::Blocked, store.Message());
    const bool repair = options.count(L"--profile-recover") != 0;
    if (repair) Require(store.State() == Status::Recoverable, "This slot does not have a recoverable failure.");
    else Require(store.State() != Status::Recoverable, store.Message() + " Repeat with --profile-recover to confirm.");
    auto prefs = store.Preferences();
    auto& settings = out.settings;
    if (prefs.Has("local"))
    {
        const auto text = prefs["local"].Dump(0);
        Require(settings.FromJson(text) && Preferences(settings).Dump(0) == text,
                "The saved profile controls or display choices are incompatible. The slot was left untouched.");
    }
    const Json* saved = store.Find(entry);
    Json progress = saved ? *saved : Json::MakeObject();
    std::string camera = progress.Has("camera") ? progress["camera"].String() : "chase";
    if (options.count(L"--profile-camera")) camera = WideToUtf8(options.at(L"--profile-camera"));
    Require(camera == "chase" || camera == "static" || camera == "orbit" || camera == "interior",
            "Unknown profile camera. Expected chase, static, orbit or interior.");
    if (repair && !store.Recover()) throw std::runtime_error(store.Message());
    if (options.count(L"--profile-set"))
    {
        if (options.count(L"--profile-key")) Bind(settings.bindings, false, WideToUtf8(options.at(L"--profile-key")));
        if (options.count(L"--profile-pad")) Bind(settings.bindings, true, WideToUtf8(options.at(L"--profile-pad")));
        if (options.count(L"--profile-vsync")) settings.vsync = On(options.at(L"--profile-vsync"));
        if (options.count(L"--profile-fullscreen")) settings.fullscreen = On(options.at(L"--profile-fullscreen"));
        prefs.Set("local", Preferences(settings));
        Require(store.SetPreferences(prefs), "Could not update these profile preferences.");
        if (options.count(L"--profile-camera"))
        {
            progress.Set("camera", camera);
            Require(store.Set(entry, progress), "Could not update this entry.");
        }
        if (!store.Save()) throw std::runtime_error(store.Message());
    }
    if (options.count(L"--player") || options.count(L"--autopilot"))
    {
        out.drivingData = selected.drivingData;
        out.raceArgs = {L"--content-index", index, L"--track", selected.file, L"--player", L"--player-car",
                        std::to_wstring(selected.model), L"--camera", Utf8ToWide(camera)};
        if (options.count(L"--autopilot")) out.raceArgs.push_back(L"--autopilot");
        if (options.count(L"--paused")) out.raceArgs.push_back(L"--paused");
        if (options.count(L"--music")) out.raceArgs.insert(out.raceArgs.end(), {L"--music", L"off"});
        if (options.count(L"--sim-only")) out.raceArgs.insert(out.raceArgs.end(), {L"--sim-only", options.at(L"--sim-only")});
        if (!settings.vsync) out.raceArgs.push_back(L"--no-vsync");
        if (settings.fullscreen) out.raceArgs.push_back(L"--fullscreen");
    }
    Json result = Preferences(settings);
    result.Set("game", game);
    result.Set("slot", double(slot));
    result.Set("track", track);
    result.Set("car", car);
    result.Set("camera", camera);
    result.Set("stored", store.State() == Status::Ready);
    if (!store.Message().empty()) result.Set("message", store.Message());
    out.message = result.Dump(0);
}
}

bool Prepare(const std::vector<std::wstring>& args, Session& out)
{
    out = Session{};
    try
    {
        PrepareChecked(Parse(args), out);
        return true;
    }
    catch (const std::exception& e)
    {
        out = Session{};
        out.message = e.what();
        return false;
    }
}
}

// Opt-in local setup. Shares installation path checks and atomic JSON writes.
// Never change the active S1 version, its bootstrap, profiles or music choices.
#include "S2Payload.inc"

struct S2Reporter
{
    S2Feedback feedback;

    void operator()(const std::string& stage, size_t done = 0, size_t total = 0, bool final = false) const
    {
        if (feedback.progress) return feedback.progress(stage, done, total, final);
        if (stage.empty()) return;
        std::fprintf(stderr, "Screamer 2 | %s", stage.c_str());
        if (total) std::fprintf(stderr, " | %zu/%zu | %zu remaining", done, total, total - done);
        std::fputc('\n', stderr);
        std::fflush(stderr);
    }

    void Media(const Json& result) const
    {
        const auto& status = result["status"].String();
        if (status == "choose" || status == "bad-choice")
        {
            std::vector<std::wstring> roots;
            for (const auto& choice : result["choices"].Items())
                roots.push_back(Utf8ToWide(choice["root"].String()));
            if (feedback.media)
            {
                feedback.media(roots, {});
                throw std::runtime_error("Choose a listed installation, then press Prepare.");
            }
            // A long list of nested roots can exceed the normal error log buffer.
            for (const auto& root : roots) (*this)("--s2-select " + WideToUtf8(Quote(root)));
            throw std::runtime_error(result["message"].String() + " Repeat with one of the listed --s2-select options.");
        }
        Require(status == "ok", (status == "wrong-game" ? "Wrong game. " : "") + result["message"].String());
        const auto& audio = result["selected"]["audio"].String();
        if (audio == "indexed") return;
        const std::string notice = "Optional CD audio is " + audio +
            ". To detect it, select the CUE file with its matching BIN in the same folder.";
        if (feedback.media) feedback.media({}, notice);
        else (*this)(notice);
    }
};

struct S2ProgressReader
{
    fs::path file;
    std::streamoff offset = 0;

    void Poll(const S2Reporter& report)
    {
        std::ifstream log(file, std::ios::binary);
        if (!log || !log.seekg(offset)) return;
        std::string line;
        while (std::getline(log, line) && !log.eof())
        {
            offset = log.tellg();
            Json message;
            if (line.empty() || line.front() != '{' || !Json::Parse(line, message)) continue;
            const auto& event = message["event"].String();
            if (event == "media")
            {
                report.Media(message);
                continue;
            }
            if (event == "invalid-archive")
                throw std::runtime_error("Invalid game data. Choose a complete, undamaged Screamer 2 installation or disc.");
            const int total = message["total"].Int(), done = message["completed"].Int();
            if (total <= 0 || done < 0 || done > total) continue;
            if (event == "sources") report("Checking source archives");
            else if (event == "decode") report("Decoding archives", done, total);
            else if (event == "audit") report("Checking completed generation");
            else if (event == "recheck") report("Rechecking the selected source");
            else if (event == "overlay") report("Checking and staging GPU packs", done, total);
            else if (event == "copy") report("Staging files", done, total);
            else if (event == "built" || event == "reused" || event == "start")
                report(event == "reused" ? "Reusing verified outputs" : "Generating local content", done, total);
        }
    }
};

// A staged index is identified by its receipt. Bind the receipt to this
// build's complete worker and check the actual files even on direct loads.
Json VerifyS2Folder(const fs::path& version, const S2Reporter* report, const std::function<void()>& poll)
{
    const auto receipt = Child(version, "receipt.json");
    Require(Hash(receipt, poll) == version.filename().u8string(), "S2 receipt changed. Run setup again.");
    const auto info = Read(receipt, "tse-s2-staged");
    const auto& tier = info["tier"].String();
    const bool gpu = tier == "gpu";
    // The pre-selection workers produced the same staged files and receipts.
    // Accept those exact builds only, with the same recipe and full file checks.
    const auto previous = gpu ? "1f8284e46aa5081986d26dc03233a64a135d6ed15a4ca0ef0e46064eb871f39c"
                              : "42c3c35feb8ea651768d7918c2f4b019736fd7a6e8b647672fdab1216d471cea";
    const auto& worker = info["worker"].String();
    Require(info["game"].String() == "s2" && (worker == (gpu ? kS2ArchiveId : kS2WorkerId) || worker == previous) &&
            info["recipe"].String() == (gpu ? kS2GpuRecipe : kS2OfflineRecipe) &&
            (gpu || tier == "cpu" || tier == "offline-hd") && info["tracks"].Int() > 0 && info["cars"].Int() > 0,
            "Stale S2 content. Rerun --install-s2 with the current tools.");
    Require(info["archives"].String().size() == 64 && info["source"].String().size() == 64 &&
            info["snapshot"].String().size() == 64, "S2 source identity is missing");
    if (gpu)
        Require(info["base_recipe"].String() == kS2OfflineRecipe && info["prepared"].String().size() == 64 &&
                info["backend"].String().size() == 64 && info["packs"].Int() == 2LL * info["tracks"].Int(),
                "Incomplete S2 GPU provenance. Reimport the matching offline HD and GPU outputs.");
    const auto files = Files(info["files"], false);
    Require(Contains(files, "content-index.json"), "Missing S2 index receipt");
    InstallProgress progress = [report](const char* stage, size_t done, size_t total) {
        if (report) (*report)(stage, done, total);
    };
    SetupInstall verification{progress, {}};
    verification.Start("Checking installed files", files.size());
    Verify(version, files, &verification, poll);
    std::set<std::string> expected = {"receipt.json"};
    for (const auto& file : files) expected.insert(file.path);
    for (const auto& item : fs::recursive_directory_iterator(version))
    {
        if (poll) poll();
        NoReparse(item.path());
        const auto relative = item.path().lexically_relative(version).generic_u8string();
        if (item.is_directory() && relative == "tracks") continue;
        Require(expected.erase(relative) == 1, "Unexpected file in staged S2 content");
    }
    Require(expected.empty(), "Incomplete S2 installation");
    return info;
}

struct VerifiedS2
{
    ContentIndex index;
    Json receipt;
};

// Setup checks a new version while the old one is still selected. Every other
// caller also has to establish that this version is the active selection.
VerifiedS2 CheckS2Index(const fs::path& version, const S2Reporter* report, const std::function<void()>& poll)
{
    auto receipt = VerifyS2Folder(version, report, poll);
    if (poll) poll();
    const auto indexPath = Child(version, "content-index.json");
    // A missing marker must never turn an installed index into an
    // unchecked development file.
    Json raw;
    Require(Json::ReadFile(indexPath.wstring(), raw) && raw["format"].String() == "openscreamer-content-index" &&
            raw["version"].Number() == 1 && raw["s2_install"].Number() == 1 &&
            raw["routes"].Size() == 0 && !raw.Has("world_map") && !raw.Has("s1_frontend"),
            "Invalid installed S2 index. Repair with --install-s2.");
    auto index = InstalledS2Reader::Read(indexPath.wstring(), raw);
    if (poll) poll();
    const bool hd = receipt["tier"].String() != "cpu";
    const auto* game = index.Game("s2");
    Require(index.games.size() == 1 && game &&
            raw["tracks"].Size() == index.tracks.size() && raw["cars"].Size() == index.cars.size() &&
            int(index.tracks.size()) == receipt["tracks"].Int() && int(index.cars.size()) == receipt["cars"].Int(),
            "Invalid S2 index coverage");
    auto complete = [](const std::vector<size_t>& entries, size_t count) {
        return entries.size() == count && std::set<size_t>(entries.begin(), entries.end()).size() == count;
    };
    const auto& listed = raw["games"][size_t(0)];
    Require(listed["tracks"].Size() == index.tracks.size() && complete(game->tracks, index.tracks.size()) &&
            listed["cars"].Size() == index.cars.size() && complete(game->cars, index.cars.size()),
            "Incomplete S2 game roster");
    const auto files = Files(receipt["files"], false);
    std::set<std::string> roster, layouts, scenes;
    for (const auto& car : index.cars)
        Require(car.game == "s2" && !car.part.empty() && car.id == "s2_" + Lower(car.part) &&
                roster.insert(car.id).second, "Invalid S2 vehicle");
    for (size_t i = 0; i < index.tracks.size(); ++i)
    {
        // The general loader tolerates unresolved files in loose development
        // indices. A published list must describe exactly the sets we loaded.
        const auto& track = index.tracks[i];
        Require(track.game == "s2" && layouts.insert(track.id).second && track.sets.size() == 2 &&
                raw["tracks"][i]["sets"].Size() == track.sets.size(),
                "Missing or duplicate S2 track or roster");
        // scan_s2 derives the ID, both scene stems and the sky from the
        // same lighting choice. Captions need not be unique or in English.
        const auto stem = Lower(track.base) + (track.variant == "night" ? "n" : "d");
        Require(track.base.size() > 2 && track.base.rfind("S2", 0) == 0 &&
                (track.variant == "day" || track.variant == "night") &&
                raw["tracks"][i]["sky"].String() == track.variant && track.id == "s2_" + stem.substr(2),
                "S2 lighting differs from the selected layout");
        std::set<std::string> cars;
        for (const auto& group : track.sets)
        {
            if (poll) poll();
            const auto path = Root(group.file);
            const auto name = path.lexically_relative(version).generic_u8string();
            const auto scene = Lower(name);
            Require(!group.cars.empty() && group.cars.size() <= 16 && group.hd == hd &&
                    (scene == "tracks/" + stem + ".scrm" || scene == "tracks/" + stem + "_cars2.scrm") &&
                    Within(path, version / L"tracks") &&
                    Contains(files, name) && scenes.insert(scene).second,
                    "S2 track or tier does not match the receipt");
            std::vector<std::string> bodies;
            for (const auto& id : group.cars)
            {
                const auto* car = index.Car(id);
                Require(car && cars.insert(id).second, "Missing or duplicate S2 car selection");
                bodies.push_back(car->part + "_body");
            }
            ReadTrackInfo(path, bodies);
        }
        Require(cars == roster, "Incomplete S2 car selection");
    }
    if (report)
        (*report)("Verified " + std::to_string(index.tracks.size()) + " layouts and " +
                  std::to_string(index.cars.size()) + " cars (" + receipt["tier"].String() + ")");
    return {std::move(index), std::move(receipt)};
}

// Atomic publication can replace a pointer while the selector reads it. Share
// deletion so this reader cannot make setup, detach or rollback fail.
Json ReadSelection(const fs::path& path, const char* format)
{
    NoReparse(path);
    generation_process::Handle file{CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_DELETE,
                                               nullptr, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr)};
    LARGE_INTEGER size{};
    Require(file.value != INVALID_HANDLE_VALUE && GetFileSizeEx(file.value, &size) &&
            size.QuadPart > 0 && size.QuadPart <= 1024 * 1024, "Missing or oversized installation pointer");
    std::string text(size_t(size.QuadPart), '\0');
    DWORD count = 0;
    Json value;
    Require(ReadFile(file.value, text.data(), DWORD(text.size()), &count, nullptr) && count == text.size() &&
            Json::Parse(text, value) && value["schema"].Number() == 1 && value["format"].String() == format,
            "Invalid installation pointer");
    return value;
}

VerifiedS2 LoadSelectedS2(const fs::path& version, const S2Reporter* report = nullptr,
                          const std::function<void()>& poll = {})
{
    const auto versions = version.parent_path();
    const auto slot = versions.parent_path();
    Require(versions.filename() == L"versions" && slot.filename() == L"s2-local",
            "Not an installed S2 version. Run --install-s2.");
    Read(Child(slot, "owner.json"), "tse-s2-root");
    auto selection = [&] {
        auto state = ReadSelection(Child(slot, "current.json"), "tse-s2-selection");
        Require(state["id"].String() == version.filename().u8string(),
                "This S2 version is no longer selected. Run --install-s2-check.");
        return state["tier"].String();
    };
    const auto tier = selection();
    auto result = CheckS2Index(version, report, poll);
    // A runtime load does not hold the setup writer lock while hashing.
    Require(tier == result.receipt["tier"].String() && selection() == tier,
            "S2 selection changed or has the wrong tier. Run --install-s2-check.");
    return result;
}

// One background check per installed selector. A directory signal invalidates
// the result even if the player was on another page when the selection changed.
struct S2SelectorCheck
{
    struct CloseWatch { void operator()(HANDLE h) const { FindCloseChangeNotification(h); } };
    using Watch = std::unique_ptr<void, CloseWatch>;
    fs::path version;
    Watch installation, active, selection, content;
    S2MenuStatus status = S2MenuStatus::Checking;
    bool hostCheckFailed = false;
    std::atomic<bool> stop{false};
    std::future<void> worker; // joins before the watches and cancellation flag are destroyed

    ~S2SelectorCheck() { stop = true; }

    static Watch Observe(const fs::path& path, bool subtree)
    {
        const HANDLE h = FindFirstChangeNotificationW(path.c_str(), subtree,
            FILE_NOTIFY_CHANGE_FILE_NAME | FILE_NOTIFY_CHANGE_DIR_NAME | FILE_NOTIFY_CHANGE_LAST_WRITE);
        Require(h != INVALID_HANDLE_VALUE, "Cannot monitor the installation");
        return Watch(h);
    }

    bool Changed() const
    {
        for (auto h : {installation.get(), active.get(), selection.get(), content.get()})
            if (h && WaitForSingleObject(h, 0) != WAIT_TIMEOUT) return true;
        return false;
    }

    void Check()
    {
        status = S2MenuStatus::Unlisted;
        hostCheckFailed = false;
        try
        {
            const auto poll = [this] {
                if (stop || Changed()) throw std::runtime_error("Selector check superseded");
            };
            const auto root = version.parent_path().parent_path();
            NoReparse(version);
            installation = Observe(root, false);
            ReadSelection(Child(root, "installation.json"), "tse-install-root");
            const auto state = ReadSelection(Child(root, "current.json"), "tse-active-version");
            const auto& current = state["current"];
            if (ReleaseId(current["id"]) != version.filename().u8string()) return;
            active = Observe(version, true);
            const auto manifest = Child(version, "version.json");
            const auto info = Read(manifest, "tse-installed-version");
            if (Hash(manifest, poll) != current["sha256"].String() ||
                info["content_index"].String() != "content/_tse_index.json") return;
            const auto files = Files(info["files"], false);
            const auto listed = std::find_if(files.begin(), files.end(), [](const File& f) {
                return f.path == "content/_tse_index.json";
            });
            if (listed == files.end()) return;
            Verify(version, {*listed}, nullptr, poll);

            status = S2MenuStatus::Invalid;
            const auto slot = Child(root, "s2-local");
            if (!fs::exists(slot)) { status = S2MenuStatus::Unlisted; return; }
            // Staging a different version can write many large files. Only
            // watch the pointer's directory and the selected version's tree.
            selection = Observe(slot, false);
            Read(Child(slot, "owner.json"), "tse-s2-root");
            const auto pointer = Child(slot, "current.json");
            if (!fs::exists(pointer)) { status = S2MenuStatus::Detached; return; }
            const auto stateS2 = ReadSelection(pointer, "tse-s2-selection");
            if (!stateS2.Has("id") && stateS2.Size() == 2) { status = S2MenuStatus::Detached; return; }
            // A directly invoked child can inherit a short path. Match the normalized scene paths.
            const auto selected = Root(Child(slot, "versions/" + ReleaseId(stateS2["id"])));
            content = Observe(selected, true);
            LoadSelectedS2(selected, nullptr, poll);
            status = S2MenuStatus::Verified;
        }
        catch (const std::exception&)
        {
            // A host read failure shares the generic notice with an absent S2
            // workspace. Only the failure needs another check on entry.
            hostCheckFailed = status == S2MenuStatus::Unlisted;
        }
    }

    S2MenuStatus Status(S2MenuQuery query)
    {
        const bool wait = query == S2MenuQuery::Wait;
        // Never block a live row lookup. A script can await the initial
        // result and one refresh if setup changed it during verification.
        for (int attempt = 0; ; ++attempt)
        {
            if (worker.valid())
            {
                if (!wait && worker.wait_for(std::chrono::seconds(0)) != std::future_status::ready)
                    return S2MenuStatus::Checking;
                worker.get();
            }
            // Releasing an exclusive reader sends no directory notification.
            // Retry a failed check once on title entry, never on a row refresh.
            const bool retry = query == S2MenuQuery::Enter && (hostCheckFailed || status == S2MenuStatus::Invalid);
            if (!retry && status != S2MenuStatus::Checking && !Changed()) return status;
            if (attempt == 2) return S2MenuStatus::Checking;
            installation.reset();
            active.reset();
            selection.reset();
            content.reset();
            try { worker = std::async(std::launch::async, [this] { Check(); }); }
            catch (const std::exception&) { return status = S2MenuStatus::Invalid; }
            if (!wait) return S2MenuStatus::Checking;
        }
    }
};

std::wstring S2CancelName(const std::string& id)
{
    return L"Local\\TSE-S2-setup-" + Utf8ToWide(id);
}

void PrepareS2(const fs::path& slot, const Options& opt, const S2Reporter& report)
{
    const auto source = Root(opt.originals);
    const auto tier = opt.tier.empty() ? L"cpu" : opt.tier;
    const auto id = Unique();
    const auto work = Child(slot, "attempt-" + id);
    const auto prepared = opt.content.empty() ? fs::path() : Root(opt.content);
    const auto cache = Child(slot, "cache") / tier;
    NoReparse(cache);
    Require(fs::create_directory(work) && fs::create_directory(work / L"temp"), "Cannot create S2 staging folder");
    generation_process::Handle signal{CreateEventW(nullptr, TRUE, FALSE, S2CancelName(id).c_str())};
    Require(signal.value && GetLastError() != ERROR_ALREADY_EXISTS, "Cannot start an isolated S2 setup");
    Json pending = Document("tse-s2-attempt");
    pending.Set("id", id);
    AtomicWrite(Child(slot, "attempt.json"), pending);
    auto check = [&] {
        report(""); // Allow cancellation even while the worker is quiet.
        Require(WaitForSingleObject(signal.value, 0) == WAIT_TIMEOUT,
                "S2 setup cancelled. Previous content retained. Repeat --install-s2 to resume.");
    };
    auto finish = [&](const char* stage) {
        check();
        // Stop accepting new CLI cancellation requests when the window
        // disables cancellation, before changing the selected version.
        CloseHandle(signal.value);
        signal.value = nullptr;
        report(stage, 0, 0, true);
    };
    report("Checking private Python and worker");
    fs::path python;
    try { python = ToolchainSetup::Verified(ToolchainSetup::Tool::Python) / L"python.exe"; }
    catch (const std::exception&)
    {
        throw std::runtime_error("Private Python is missing or damaged. Run tse.exe --install-python "
                                 "--python-archives DIR with the offline archives, then retry.");
    }
    check();
    const auto archive = work / L"worker.zip";
    std::ofstream out(archive, std::ios::binary);
    out.write(reinterpret_cast<const char*>(kS2Worker), sizeof(kS2Worker));
    out.close();
    Require(out && Hash(archive) == kS2ArchiveId, "Cannot stage the S2 worker. Check free disk space.");
    Require(generation_process::Execute(python, work, L"-m zipfile -e worker.zip worker", work / "unpack.log", check) == 0,
            "Cannot unpack S2 generation tools. Check disk space and private Python.");
    ToolchainSetup::VerifyResources(work / "worker", {std::begin(kS2Files), std::end(kS2Files)},
                                    "The S2 generator changed. Rebuild the local setup executable.");
    const bool gpu = tier == L"gpu";
    std::wstring args = gpu ? L"-u worker/tools/s2/s2_gpu_setup.py" : L"-u worker/tools/s2/s2_setup.py";
    args += L" --originals " + Quote(source.wstring());
    if (!opt.selection.empty()) args += L" " + Quote(L"--select=" + opt.selection);
    args += gpu ? L" --overlay " + Quote(Root(opt.gpuOverlay).wstring()) : L" --tier " + tier;
    args += prepared.empty() ? L" --cache " + Quote(cache.wstring()) : L" --prepared " + Quote(prepared.wstring());
    const auto pointer = Child(slot, "current.json");
    std::string reuse;
    if (prepared.empty() && fs::is_regular_file(pointer))
    {
        try
        {
            const auto prior = Read(pointer, "tse-s2-selection");
            if (!prior["id"].String().empty() && prior["tier"].String() == WideToUtf8(tier))
            {
                const auto folder = Child(slot, "versions/" + ReleaseId(prior["id"]));
                report("Checking the previous installation");
                const auto priorVersion = LoadSelectedS2(folder, &report, check);
                reuse = priorVersion.receipt["archives"].String();
                args += L" --reuse " + Quote(Utf8ToWide(reuse));
            }
        }
        catch (const std::exception&)
        {
            check(); // Cancellation must not trigger repair.
            report("Previous S2 content needs repair");
        }
    }
    report("Looking for Screamer 2 installations");
    S2ProgressReader log{work / L"generation.log"};
    const DWORD code = generation_process::Execute(python, work, args, log.file, [&] { check(); log.Poll(report); });
    if (gpu)
        Require(code == 0, "S2 GPU import failed. Check matching offline HD and GPU outputs, originals and free space. "
                           "See s2-local/attempt-" + id + "/generation.log");
    Require(code == 0, "S2 setup failed. Check source, tier and disk space. See s2-local/attempt-" + id + "/generation.log");
    check();
    if (!reuse.empty() && fs::is_regular_file(work / "reuse.json"))
    {
        Require(Read(work / "reuse.json", "tse-s2-reuse")["archives"].String() == reuse, "S2 source mismatch");
        finish("Reused the verified installation. No content was replaced.");
        return;
    }
    const auto candidate = Child(work, "candidate");
    const auto receipt = Child(candidate, "receipt.json");
    auto info = Read(receipt, "tse-s2-staged");
    Require(info["tier"].String() == WideToUtf8(tier), "S2 quality tier changed during setup");
    info.Set("worker", gpu ? kS2ArchiveId : kS2WorkerId);
    info.Set("attempt", id);
    AtomicWrite(receipt, info);
    const auto digest = Hash(receipt);
    const auto versions = Child(slot, "versions");
    fs::create_directories(versions);
    const auto version = Child(versions, digest);
    fs::rename(candidate, version);
    report("Checking installed bytes and runtime index");
    CheckS2Index(version, &report, check);
    Json state = Document("tse-s2-selection");
    state.Set("id", digest);
    state.Set("tier", info["tier"]);
    finish("Selecting verified content");
    AtomicWrite(pointer, state);
    report("Prepared local content. The S2 selector stays disabled.");
}

void InstallS2(const fs::path& root, const Options& opt, const S2Reporter& report = {})
{
    const auto slot = Child(root, "s2-local");
    const auto pointer = Child(slot, "current.json");
    if (fs::exists(slot)) Read(Child(slot, "owner.json"), "tse-s2-root");
    if (opt.operation == L"--install-s2-cancel")
    {
        const auto pending = Read(Child(slot, "attempt.json"), "tse-s2-attempt");
        generation_process::Handle signal{OpenEventW(EVENT_MODIFY_STATE, FALSE,
                                                    S2CancelName(ReleaseId(pending["id"])).c_str())};
        Require(signal.value && SetEvent(signal.value), "No cancellable S2 preparation is running");
        return;
    }
    if (opt.operation == L"--install-s2")
    {
        if (opt.tier == L"gpu")
            Require(!opt.content.empty() && !opt.gpuOverlay.empty(),
                    "GPU import requires offline HD --local-content and a matching --s2-gpu-overlay folder");
        else
            Require(opt.gpuOverlay.empty(), "Choose the GPU tier to import a GPU overlay");
        for (const auto& name : {opt.originals, opt.content, opt.gpuOverlay})
        {
            if (name.empty()) continue;
            const auto input = Root(name);
            Require(fs::exists(input) && !Within(slot, input) && !Within(input, slot),
                    "Choose existing S2 inputs outside the generation and installation workspace");
        }
        if (!fs::exists(slot))
        {
            fs::create_directories(root);
            // S1 resumes a partial bootstrap only in its original bounded directory.
            // Publish the first S2 workspace under the same root lock as S1 setup.
            Lock publish(root, CREATE_NEW);
            Require(!fs::exists(Child(root, ".installation-pending.json")) ||
                    fs::is_regular_file(Child(root, "installation.json")),
                    "Finish the interrupted S1 installation first or choose a separate S2 installation root.");
            const auto draft = Child(root, ".s2-root-" + Unique());
            Require(fs::create_directory(draft), "Cannot stage the S2 workspace");
            AtomicWrite(draft / "owner.json", Document("tse-s2-root"));
            Require(MoveFileExW(draft.c_str(), slot.c_str(), MOVEFILE_WRITE_THROUGH) != 0,
                    "S2 workspace is occupied or not writable");
        }
        Read(Child(slot, "owner.json"), "tse-s2-root");
        Lock lock(slot);
        PrepareS2(slot, opt, report);
        return;
    }
    Require(fs::is_regular_file(pointer), "No staged S2 installation");
    Lock lock(slot);
    const auto state = Read(pointer, "tse-s2-selection");
    Require(!state["id"].String().empty(), "S2 content is detached");
    if (opt.operation == L"--install-s2-detach")
    {
        AtomicWrite(pointer, Document("tse-s2-selection"));
        report("Detached S2. Installed files and other games are unchanged.");
        return;
    }
    const auto version = Child(slot, "versions/" + ReleaseId(state["id"]));
    LoadSelectedS2(version, &report);
    std::printf("%s\n", state.Dump(2).c_str());
    std::fflush(stdout);
}

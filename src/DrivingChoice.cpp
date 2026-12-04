#include "DrivingChoice.h"

#include "Common.h"

#include <cctype>

DrivingChoice ChooseDrivingModel(const DrivingChoiceInput& in)
{
    DrivingChoice c;
    if (!in.requested.empty())
    {
        c.explicitRequest = true;
        if (in.requested == "arcade")
        {
            c.model = DrivingModelKind::Arcade;
            c.dataIgnored = in.haveData;
            c.reason = "explicit --driving arcade";
        }
        else if (in.requested == "classic")
        {
            c.model = in.haveData ? DrivingModelKind::Classic : DrivingModelKind::Error;
            c.reason = in.haveData ? "explicit --driving classic"
                                   : "--driving classic needs --driving-data FILE (tools/s1_drive_data.py writes it from "
                                     "your original S1 files; the local generation puts it in the content)";
        }
        else
        {
            c.model = DrivingModelKind::Error;
            c.reason = "unknown driving model '" + in.requested + "' (--driving arcade|classic)";
        }
        return c;
    }
    c.dataIgnored = in.haveData;
    if (in.network)
        c.reason = "network race: multiplayer keeps the arcade model";
    else if (!in.s1Track)
        c.reason = "not an original Screamer 1 track";
    else if (!in.haveData)
        c.reason = "this content has no classic S1 driving data (generated before it existed): the arcade model "
                   "drives; content from the current local generation plays S1 races with the classic model";
    else
    {
        c.model = DrivingModelKind::Classic;
        c.dataIgnored = false;
        c.reason = "the content's classic S1 driving data";
    }
    return c;
}

std::string DrivingChoiceTrackStem(const std::wstring& trackFile)
{
    const size_t slash = trackFile.find_last_of(L"/\\");
    std::wstring stem = slash == std::wstring::npos ? trackFile : trackFile.substr(slash + 1);
    const size_t dot = stem.find_last_of(L'.');
    if (dot != std::wstring::npos) stem.resize(dot);
    std::string out = WideToUtf8(stem);
    for (char& ch : out) ch = char(std::toupper(static_cast<unsigned char>(ch)));
    return out;
}

bool DrivingChoiceIsS1Track(const std::string& stem)
{
    return stem.size() >= 4 && stem.compare(0, 3, "MAP") == 0 && std::isdigit(static_cast<unsigned char>(stem[3])) != 0;
}

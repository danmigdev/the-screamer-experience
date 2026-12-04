#include "Json.h"

#include "Common.h"

#include <cmath>
#include <cstdlib>
#include <cstring>

const Json& Json::Null()
{
    static const Json null;
    return null;
}

Json& Json::Push(Json v)
{
    if (type_ != Type::Array)
    {
        *this = MakeArray();
    }
    a_.push_back(std::move(v));
    return a_.back();
}

const Json& Json::operator[](const std::string& key) const
{
    if (type_ != Type::Object) return Null();
    for (const auto& m : o_)
        if (m.first == key) return m.second;
    return Null();
}

bool Json::Has(const std::string& key) const
{
    if (type_ != Type::Object) return false;
    for (const auto& m : o_)
        if (m.first == key) return true;
    return false;
}

Json& Json::Set(const std::string& key, Json v)
{
    if (type_ != Type::Object) *this = MakeObject();
    for (auto& m : o_)
        if (m.first == key)
        {
            m.second = std::move(v);
            return m.second;
        }
    o_.emplace_back(key, std::move(v));
    return o_.back().second;
}

// ---- Parser ---------------------------------------------------------------------------------

namespace
{
struct Parser
{
    const std::string& s;
    size_t p = 0;
    std::string error;

    int Line() const
    {
        int line = 1;
        for (size_t i = 0; i < p && i < s.size(); ++i) line += s[i] == '\n';
        return line;
    }
    bool Fail(const char* what)
    {
        if (error.empty())
        {
            char buf[160];
            std::snprintf(buf, sizeof(buf), "line %d: %s", Line(), what);
            error = buf;
        }
        return false;
    }
    void Space()
    {
        while (p < s.size())
        {
            const char c = s[p];
            if (c == ' ' || c == '\t' || c == '\r' || c == '\n') ++p;
            else if (c == '/' && p + 1 < s.size() && s[p + 1] == '/') // tolerated: // comments
            {
                while (p < s.size() && s[p] != '\n') ++p;
            }
            else break;
        }
    }
    static void Utf8(std::string& out, unsigned cp)
    {
        if (cp < 0x80) out += char(cp);
        else if (cp < 0x800)
        {
            out += char(0xC0 | (cp >> 6));
            out += char(0x80 | (cp & 0x3F));
        }
        else if (cp < 0x10000)
        {
            out += char(0xE0 | (cp >> 12));
            out += char(0x80 | ((cp >> 6) & 0x3F));
            out += char(0x80 | (cp & 0x3F));
        }
        else
        {
            out += char(0xF0 | (cp >> 18));
            out += char(0x80 | ((cp >> 12) & 0x3F));
            out += char(0x80 | ((cp >> 6) & 0x3F));
            out += char(0x80 | (cp & 0x3F));
        }
    }
    bool Hex4(unsigned& v)
    {
        if (p + 4 > s.size()) return Fail("short \\u escape");
        v = 0;
        for (int i = 0; i < 4; ++i)
        {
            const char c = s[p++];
            v <<= 4;
            if (c >= '0' && c <= '9') v |= unsigned(c - '0');
            else if (c >= 'a' && c <= 'f') v |= unsigned(c - 'a' + 10);
            else if (c >= 'A' && c <= 'F') v |= unsigned(c - 'A' + 10);
            else return Fail("bad \\u escape");
        }
        return true;
    }
    bool String(std::string& out)
    {
        if (p >= s.size() || s[p] != '"') return Fail("expected a string");
        ++p;
        while (p < s.size())
        {
            const char c = s[p++];
            if (c == '"') return true;
            if (c != '\\')
            {
                out += c;
                continue;
            }
            if (p >= s.size()) break;
            const char e = s[p++];
            switch (e)
            {
            case '"': out += '"'; break;
            case '\\': out += '\\'; break;
            case '/': out += '/'; break;
            case 'b': out += '\b'; break;
            case 'f': out += '\f'; break;
            case 'n': out += '\n'; break;
            case 'r': out += '\r'; break;
            case 't': out += '\t'; break;
            case 'u':
            {
                unsigned cp = 0;
                if (!Hex4(cp)) return false;
                if (cp >= 0xD800 && cp < 0xDC00 && p + 6 <= s.size() && s[p] == '\\' && s[p + 1] == 'u')
                {
                    p += 2;
                    unsigned lo = 0;
                    if (!Hex4(lo)) return false;
                    cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00);
                }
                Utf8(out, cp);
                break;
            }
            default: return Fail("bad escape");
            }
        }
        return Fail("unterminated string");
    }
    bool Value(Json& out, int depth)
    {
        if (depth > 64) return Fail("nested too deeply");
        Space();
        if (p >= s.size()) return Fail("unexpected end");
        const char c = s[p];
        if (c == '{')
        {
            ++p;
            out = Json::MakeObject();
            Space();
            if (p < s.size() && s[p] == '}')
            {
                ++p;
                return true;
            }
            for (;;)
            {
                Space();
                std::string key;
                if (!String(key)) return false;
                Space();
                if (p >= s.size() || s[p] != ':') return Fail("expected ':'");
                ++p;
                Json v;
                if (!Value(v, depth + 1)) return false;
                out.Set(key, std::move(v));
                Space();
                if (p < s.size() && s[p] == ',')
                {
                    ++p;
                    Space();
                    if (p < s.size() && s[p] == '}') // tolerated: trailing comma
                    {
                        ++p;
                        return true;
                    }
                    continue;
                }
                if (p < s.size() && s[p] == '}')
                {
                    ++p;
                    return true;
                }
                return Fail("expected ',' or '}'");
            }
        }
        if (c == '[')
        {
            ++p;
            out = Json::MakeArray();
            Space();
            if (p < s.size() && s[p] == ']')
            {
                ++p;
                return true;
            }
            for (;;)
            {
                Json v;
                if (!Value(v, depth + 1)) return false;
                out.Push(std::move(v));
                Space();
                if (p < s.size() && s[p] == ',')
                {
                    ++p;
                    Space();
                    if (p < s.size() && s[p] == ']')
                    {
                        ++p;
                        return true;
                    }
                    continue;
                }
                if (p < s.size() && s[p] == ']')
                {
                    ++p;
                    return true;
                }
                return Fail("expected ',' or ']'");
            }
        }
        if (c == '"')
        {
            std::string str;
            if (!String(str)) return false;
            out = Json(std::move(str));
            return true;
        }
        if (s.compare(p, 4, "true") == 0)
        {
            p += 4;
            out = Json(true);
            return true;
        }
        if (s.compare(p, 5, "false") == 0)
        {
            p += 5;
            out = Json(false);
            return true;
        }
        if (s.compare(p, 4, "null") == 0)
        {
            p += 4;
            out = Json();
            return true;
        }
        if (c == '-' || (c >= '0' && c <= '9'))
        {
            const char* begin = s.c_str() + p;
            char* end = nullptr;
            const double v = std::strtod(begin, &end);
            if (end == begin) return Fail("bad number");
            p += size_t(end - begin);
            out = Json(v);
            return true;
        }
        return Fail("unexpected character");
    }
};

void Escape(std::string& out, const std::string& s)
{
    out += '"';
    for (unsigned char c : s)
    {
        switch (c)
        {
        case '"': out += "\\\""; break;
        case '\\': out += "\\\\"; break;
        case '\n': out += "\\n"; break;
        case '\r': out += "\\r"; break;
        case '\t': out += "\\t"; break;
        default:
            if (c < 0x20)
            {
                char buf[8];
                std::snprintf(buf, sizeof(buf), "\\u%04x", c);
                out += buf;
            }
            else
                out += char(c);
        }
    }
    out += '"';
}
} // namespace

bool Json::Parse(const std::string& text, Json& out, std::string* error)
{
    Parser ps{text};
    // UTF-8 byte order mark (Notepad).
    if (text.size() >= 3 && static_cast<unsigned char>(text[0]) == 0xEF && static_cast<unsigned char>(text[1]) == 0xBB &&
        static_cast<unsigned char>(text[2]) == 0xBF)
        ps.p = 3;
    Json v;
    bool ok = ps.Value(v, 0);
    if (ok)
    {
        ps.Space();
        if (ps.p != text.size()) ok = ps.Fail("text after the value");
    }
    if (!ok)
    {
        if (error) *error = ps.error;
        return false;
    }
    out = std::move(v);
    return true;
}

void Json::DumpTo(std::string& out, int indent, int depth) const
{
    auto newline = [&](int d) {
        if (indent <= 0) return;
        out += '\n';
        out.append(size_t(indent * d), ' ');
    };
    switch (type_)
    {
    case Type::Null: out += "null"; break;
    case Type::Bool: out += b_ ? "true" : "false"; break;
    case Type::Number:
    {
        char buf[40];
        if (std::isfinite(n_) && n_ == std::floor(n_) && std::fabs(n_) < 1e15)
            std::snprintf(buf, sizeof(buf), "%.0f", n_);
        else if (std::isfinite(n_))
            std::snprintf(buf, sizeof(buf), "%.9g", n_);
        else
            std::snprintf(buf, sizeof(buf), "0");
        out += buf;
        break;
    }
    case Type::String: Escape(out, s_); break;
    case Type::Array:
    {
        // Short arrays of numbers stay on one line (outlines, colours).
        bool flat = true;
        for (const Json& v : a_) flat = flat && (v.type_ == Type::Number || v.type_ == Type::Bool);
        out += '[';
        for (size_t i = 0; i < a_.size(); ++i)
        {
            if (i) out += flat || indent <= 0 ? (indent > 0 ? ", " : ",") : ",";
            if (!flat) newline(depth + 1);
            a_[i].DumpTo(out, indent, depth + 1);
        }
        if (!flat && !a_.empty()) newline(depth);
        out += ']';
        break;
    }
    case Type::Object:
        out += '{';
        for (size_t i = 0; i < o_.size(); ++i)
        {
            if (i) out += ',';
            newline(depth + 1);
            Escape(out, o_[i].first);
            out += indent > 0 ? ": " : ":";
            o_[i].second.DumpTo(out, indent, depth + 1);
        }
        if (!o_.empty()) newline(depth);
        out += '}';
        break;
    }
}

std::string Json::Dump(int indent) const
{
    std::string out;
    DumpTo(out, indent, 0);
    if (indent > 0) out += '\n';
    return out;
}

bool Json::ReadFile(const std::wstring& path, Json& out, std::string* error)
{
    FILE* f = nullptr;
    if (_wfopen_s(&f, path.c_str(), L"rb") != 0 || !f)
    {
        if (error) *error = "cannot open the file";
        return false;
    }
    std::string text;
    char buf[65536];
    size_t n;
    while ((n = std::fread(buf, 1, sizeof(buf), f)) > 0) text.append(buf, n);
    std::fclose(f);
    return Parse(text, out, error);
}

bool Json::WriteFile(const std::wstring& path) const
{
    const std::wstring tmp = path + L".tmp";
    FILE* f = nullptr;
    if (_wfopen_s(&f, tmp.c_str(), L"wb") != 0 || !f) return false;
    const std::string text = Dump(2);
    const bool ok = std::fwrite(text.data(), 1, text.size(), f) == text.size();
    std::fclose(f);
    if (!ok)
    {
        DeleteFileW(tmp.c_str());
        return false;
    }
    if (!MoveFileExW(tmp.c_str(), path.c_str(), MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH))
    {
        DeleteFileW(tmp.c_str());
        return false;
    }
    return true;
}

#pragma once

// A small JSON value, parser and writer for the front end's files (settings, the content index,
// lap records). UTF-8 text; numbers are doubles; object keys keep their order.

#include <map>
#include <memory>
#include <string>
#include <utility>
#include <vector>

class Json
{
public:
    enum class Type { Null, Bool, Number, String, Array, Object };

    Json() = default;
    Json(bool b) : type_(Type::Bool), b_(b) {}
    Json(int v) : type_(Type::Number), n_(v) {}
    Json(double v) : type_(Type::Number), n_(v) {}
    Json(float v) : type_(Type::Number), n_(v) {}
    Json(const char* s) : type_(Type::String), s_(s) {}
    Json(std::string s) : type_(Type::String), s_(std::move(s)) {}
    static Json MakeArray() { Json j; j.type_ = Type::Array; return j; }
    static Json MakeObject() { Json j; j.type_ = Type::Object; return j; }

    Type GetType() const { return type_; }
    bool IsNull() const { return type_ == Type::Null; }
    bool IsObject() const { return type_ == Type::Object; }
    bool IsArray() const { return type_ == Type::Array; }
    bool IsString() const { return type_ == Type::String; }
    bool IsNumber() const { return type_ == Type::Number; }
    bool IsBool() const { return type_ == Type::Bool; }

    // Typed reads with a fallback when the value is missing or of another type.
    bool Bool(bool fallback = false) const { return type_ == Type::Bool ? b_ : fallback; }
    double Number(double fallback = 0.0) const { return type_ == Type::Number ? n_ : fallback; }
    int Int(int fallback = 0) const { return type_ == Type::Number ? static_cast<int>(n_ < 0 ? n_ - 0.5 : n_ + 0.5) : fallback; }
    const std::string& String() const { static const std::string empty; return type_ == Type::String ? s_ : empty; }
    std::string String(const std::string& fallback) const { return type_ == Type::String ? s_ : fallback; }

    // Arrays.
    size_t Size() const { return type_ == Type::Array ? a_.size() : (type_ == Type::Object ? o_.size() : 0); }
    const Json& operator[](size_t i) const { return i < a_.size() ? a_[i] : Null(); }
    const Json& operator[](int i) const { return i >= 0 ? (*this)[size_t(i)] : Null(); }
    Json& Push(Json v);
    const std::vector<Json>& Items() const { return a_; }

    // Objects (members in insertion order).
    const Json& operator[](const std::string& key) const;
    const Json& operator[](const char* key) const { return (*this)[std::string(key)]; }
    bool Has(const std::string& key) const;
    Json& Set(const std::string& key, Json v); // replaces an existing member
    const std::vector<std::pair<std::string, Json>>& Members() const { return o_; }

    // Text. Parse returns false (and a message with the line) on a syntax error.
    static bool Parse(const std::string& text, Json& out, std::string* error = nullptr);
    std::string Dump(int indent = 2) const;

    static bool ReadFile(const std::wstring& path, Json& out, std::string* error = nullptr);
    // Writes through a temporary file and a rename, so a crash never leaves half a file.
    bool WriteFile(const std::wstring& path) const;

private:
    static const Json& Null();
    void DumpTo(std::string& out, int indent, int depth) const;

    Type type_ = Type::Null;
    bool b_ = false;
    double n_ = 0.0;
    std::string s_;
    std::vector<Json> a_;
    std::vector<std::pair<std::string, Json>> o_;
};

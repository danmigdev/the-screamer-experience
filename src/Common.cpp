#include "Common.h"

#include <cstdarg>
#include <wincodec.h>
#include <stdexcept>

static void LogV(const char* prefix, const char* fmt, va_list args)
{
    char buf[2048];
    vsnprintf(buf, sizeof(buf), fmt, args);
    std::fprintf(stdout, "%s%s\n", prefix, buf);
    std::fflush(stdout);
    OutputDebugStringA(prefix);
    OutputDebugStringA(buf);
    OutputDebugStringA("\n");
}

void LogInfo(const char* fmt, ...)
{
    va_list a;
    va_start(a, fmt);
    LogV("[info]  ", fmt, a);
    va_end(a);
}

void LogWarn(const char* fmt, ...)
{
    va_list a;
    va_start(a, fmt);
    LogV("[warn]  ", fmt, a);
    va_end(a);
}

void LogError(const char* fmt, ...)
{
    va_list a;
    va_start(a, fmt);
    LogV("[error] ", fmt, a);
    va_end(a);
}

void ThrowHr(HRESULT hr, const char* expr, const char* file, int line)
{
    char buf[1024];
    snprintf(buf, sizeof(buf), "%s failed with HRESULT 0x%08X (%s:%d)", expr,
             static_cast<unsigned>(hr), file, line);
    throw std::runtime_error(buf);
}

std::string WideToUtf8(const std::wstring& w)
{
    if (w.empty()) return {};
    int n = WideCharToMultiByte(CP_UTF8, 0, w.c_str(), (int)w.size(), nullptr, 0, nullptr, nullptr);
    std::string s(n, '\0');
    WideCharToMultiByte(CP_UTF8, 0, w.c_str(), (int)w.size(), &s[0], n, nullptr, nullptr);
    return s;
}

std::wstring Utf8ToWide(const std::string& s)
{
    if (s.empty()) return {};
    int n = MultiByteToWideChar(CP_UTF8, 0, s.c_str(), (int)s.size(), nullptr, 0);
    std::wstring w(n, L'\0');
    MultiByteToWideChar(CP_UTF8, 0, s.c_str(), (int)s.size(), &w[0], n);
    return w;
}

std::wstring GetExecutableDir()
{
    wchar_t path[MAX_PATH];
    DWORD n = GetModuleFileNameW(nullptr, path, MAX_PATH);
    std::wstring p(path, n);
    size_t slash = p.find_last_of(L"\\/");
    return slash == std::wstring::npos ? L"." : p.substr(0, slash);
}

bool ReadImageRgba(const std::wstring& path, std::vector<uint8_t>& rgba, UINT& width, UINT& height)
{
    ComPtr<IWICImagingFactory> factory;
    ComPtr<IWICBitmapDecoder> decoder;
    ComPtr<IWICBitmapFrameDecode> frame;
    ComPtr<IWICFormatConverter> converter;
    if (FAILED(CoCreateInstance(CLSID_WICImagingFactory, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&factory))))
        return false;
    if (FAILED(factory->CreateDecoderFromFilename(path.c_str(), nullptr, GENERIC_READ, WICDecodeMetadataCacheOnDemand,
                                                  &decoder)))
        return false;
    if (FAILED(decoder->GetFrame(0, &frame)) || FAILED(frame->GetSize(&width, &height))) return false;
    if (FAILED(factory->CreateFormatConverter(&converter)) ||
        FAILED(converter->Initialize(frame.Get(), GUID_WICPixelFormat32bppRGBA, WICBitmapDitherTypeNone, nullptr, 0.0,
                                     WICBitmapPaletteTypeCustom)))
        return false;
    rgba.resize(size_t(width) * height * 4);
    return SUCCEEDED(converter->CopyPixels(nullptr, width * 4, static_cast<UINT>(rgba.size()), rgba.data()));
}

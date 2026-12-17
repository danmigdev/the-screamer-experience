#include "Flipbook.h"
#include <cmath>
#include <cstring>
#include <iostream>
#include <limits>
#include <stdexcept>

static size_t checks = 0;
static void Check(bool value) { ++checks; if (!value) throw std::runtime_error("animation contract failed"); }
static void Put(std::vector<uint8_t>& data, size_t offset, uint32_t value) { std::memcpy(data.data()+offset,&value,4); }
static std::vector<uint8_t> Fixture()
{
    std::vector<uint8_t> data(3*256*4,0);
    Put(data,2048,kFlipbookMagic); Put(data,2052,260); Put(data,2056,1); Put(data,2060,2);
    Put(data,2064,0); Put(data,2068,uint32_t(-256));
    return data;
}
int main()
{
    auto valid=Fixture();
    auto tables=FindFlipbooks(valid,256,3);
    Check(tables.size()==1);
    const auto table=tables.at(FlipbookKey(260,1));
    Check(FlipbookColour(table)==((253u<<24)|(1u<<16)|1u));
    for (const auto& mutation : {std::pair<size_t,uint32_t>{2060,0}, {2060,253}, {2064,1},
                                 {2068,252}, {2068,uint32_t(-300)}, {2056,256}})
    {
        auto bytes=valid; Put(bytes,mutation.first,mutation.second);
        Check(FindFlipbooks(bytes,256,3).empty());
    }
    auto crossing=valid; Put(crossing,2052,250); Put(crossing,2056,255); Put(crossing,2068,uint32_t(-240));
    Check(FindFlipbooks(crossing,256,3).size()==1);
    Check(FindFlipbooks(valid,255,3).empty());
    valid.pop_back(); Check(FindFlipbooks(valid,256,3).empty());
    Vertex vertex{}; vertex.pattern=(7u<<29)|(17u<<16)|kPatternWaterfall; vertex.texBase=260; vertex.texSize=1;
    std::vector<Vertex> vertices{vertex};
    Check(RestoreOriginalAnimation(vertices,tables)==1);
    Check((vertices[0].pattern>>29)==7 && ((vertices[0].pattern>>16)&kHdMaterialMask)==17);
    Check(IsFlipbookVertex(vertices[0]) && vertices[0].color==FlipbookColour(table));
    for (double t : {-1.0,0.0,1.0,100.0}) Check(FlipbookFrameAt(22,t)<22);
    Check(FlipbookFrameAt(22,std::numeric_limits<double>::quiet_NaN())==0);
    Check(FlipbookFrameAt(253,0.5)==0);
    Check(FlipbookPhaseAt(std::numeric_limits<double>::infinity())==0.0f);
    // A slow two-frame loop must advance even between source keys. Sample
    // the same clock at several rates and across multiple last-to-first seams.
    for (int hz : {30, 60, 144})
    {
        float previous = 0.0f;
        for (int i = 1; i <= 5 * hz; ++i)
        {
            const double t = double(i) / hz;
            const float phase = FlipbookPhaseAt(t);
            Check(phase >= 0.0f && phase < 1.0f);
            float delta = phase - previous;
            if (delta < 0.0f) delta += 1.0f;
            Check(std::abs(delta - 1.2f / hz) < 0.0002f);
            for (uint32_t count : {2u, 5u, 252u})
            {
                const double clock = t * 0.3 - std::floor(t * 0.3);
                const uint32_t key = (uint32_t(clock * 65535.0) & 0x3fffu) * count >> 14;
                Check(uint32_t(phase * count) == key && FlipbookFrameAt(count,t) == key);
            }
            previous = phase;
        }
    }
    std::cout << "Animation native checks passed: " << checks << '\n';
}

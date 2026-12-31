// Runs one program on the core and writes the final memory. Usage: sim <program.hex> <memory.hex> <seed>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <memory>
#include <vector>

#include "Vrv_top.h"
#include "verilated.h"

static constexpr uint32_t kWords = 16384;
static constexpr uint64_t kMaxCycles = 2000000;

int main(int argc, char** argv) {
    if (argc != 4) return 2;
    std::vector<uint32_t> mem(kWords, 0);
    FILE* in = std::fopen(argv[1], "r");
    if (!in) return 2;
    for (uint32_t i = 0; i < kWords && std::fscanf(in, "%x", &mem[i]) == 1; ++i) {}
    std::fclose(in);

    // Random memory delays exercise the stall paths of the core
    uint32_t rng = static_cast<uint32_t>(std::strtoul(argv[3], nullptr, 0)) | 1;
    auto next = [&rng] {
        rng ^= rng << 13;
        rng ^= rng >> 17;
        rng ^= rng << 5;
        return rng;
    };

    auto ctx = std::make_unique<VerilatedContext>();
    auto top = std::make_unique<Vrv_top>(ctx.get());
    top->resetn = 0;
    top->mem_ready = 0;
    uint64_t cycles = 0;
    bool bad_address = false;
    for (; cycles < kMaxCycles && !top->trap && !bad_address; ++cycles) {
        top->clk = 0;
        top->resetn = cycles >= 4;
        top->eval();
        top->mem_ready = 0;
        if (top->resetn && top->mem_valid && next() % 4 != 0) {
            const uint32_t word = top->mem_addr >> 2;
            if (word >= kWords) {
                bad_address = true;
                break;
            }
            top->mem_ready = 1;
            top->mem_rdata = mem[word];
            for (int lane = 0; lane < 4; ++lane) {
                if (top->mem_wstrb >> lane & 1) {
                    const uint32_t mask = 0xffu << (8 * lane);
                    mem[word] = (mem[word] & ~mask) | (top->mem_wdata & mask);
                }
            }
        }
        top->eval();
        top->clk = 1;
        top->eval();
    }
    top->final();
    if (bad_address || !top->trap) {
        std::printf("status=%s cycles=%llu\n", bad_address ? "bad-address" : "timeout",
                    static_cast<unsigned long long>(cycles));
        return 1;
    }

    FILE* out = std::fopen(argv[2], "w");
    if (!out) return 2;
    for (uint32_t w : mem) std::fprintf(out, "%08x\n", w);
    std::fclose(out);
    std::printf("status=done cycles=%llu\n", static_cast<unsigned long long>(cycles));
    return 0;
}

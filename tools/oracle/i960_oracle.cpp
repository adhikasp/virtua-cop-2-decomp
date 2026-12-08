// Reference oracle: disassemble every 4-byte-aligned word of an image with
// MAME's own (unmodified) i960 disassembler and print "addr len text".
//
//   g++ -O2 -o i960_oracle i960_oracle.cpp upstream/i960dis.cpp
//   ./i960_oracle build/program.bin > build/mame_ref.txt
//
// The output is compared against this project's Python port by
// tools/check_disasm.py, which is what makes "byte-exact" a tested claim
// rather than an assertion.
#include "upstream/emu.h"        // shim: the util:: bits MAME's file expects
#include "upstream/i960dis.h"    // MAME, unmodified

#include <cstdio>
#include <vector>
#include <string>

class ImageBuffer : public util::disasm_interface::data_buffer
{
public:
	explicit ImageBuffer(std::vector<u8> d) : m_data(std::move(d)) {}
	u8  r8 (offs_t pc) const override { return rd(pc, 1); }
	u16 r16(offs_t pc) const override { return rd(pc, 2); }
	u32 r32(offs_t pc) const override { return rd(pc, 4); }
	u64 r64(offs_t pc) const override { return rd(pc, 8); }

private:
	u64 rd(offs_t pc, unsigned n) const
	{
		u64 v = 0;
		for (unsigned i = 0; i < n; i++)
		{
			u8 b = (pc + i) < m_data.size() ? m_data[pc + i] : 0;
			v = (v << 8) | b;
		}
		return v;
	}
	std::vector<u8> m_data;
};

int main(int argc, char **argv)
{
	if (argc < 2)
	{
		std::fprintf(stderr, "usage: %s image.bin\n", argv[0]);
		return 1;
	}
	std::FILE *fp = std::fopen(argv[1], "rb");
	if (!fp) { std::perror(argv[1]); return 1; }
	std::vector<u8> data;
	u8 chunk[65536];
	size_t n;
	while ((n = std::fread(chunk, 1, sizeof(chunk), fp)) > 0)
		data.insert(data.end(), chunk, chunk + n);
	std::fclose(fp);

	ImageBuffer buf(data);
	i960_disassembler dis;
	std::ostringstream out;

	for (offs_t pc = 0; pc < data.size(); pc += 4)
	{
		out.str("");
		offs_t len = dis.disassemble(out, pc, buf, buf);
		std::printf("%08x %u %s\n", pc, len & 0xffff, out.str().c_str());
	}
	return 0;
}

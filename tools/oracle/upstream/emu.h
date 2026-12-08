// Minimal stand-ins for the handful of MAME utilities i960dis.cpp uses, so the
// *unmodified* MAME disassembler can be compiled and run as a reference oracle
// to check this project's port against.
#pragma once

#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
#include <ostream>
#include <sstream>

using u8 = uint8_t;
using u16 = uint16_t;
using u32 = uint32_t;
using u64 = uint64_t;
using s8 = int8_t;
using offs_t = u32;

#define STEP_OVER  0x10000
#define STEP_OUT   0x20000
#define STEP_COND  0x40000
#define SUPPORTED  0x80000

namespace util
{
inline int64_t sext(int64_t value, int bits)
{
	int64_t sign = int64_t(1) << (bits - 1);
	return (value ^ sign) - sign;
}

// MAME's real util::string_format/stream_format are variadic templates that
// accept std::string arguments; varargs are not safe to pass one through, so
// unwrap std::string to const char* first.
inline const char *cv(const std::string &s) { return s.c_str(); }
inline const char *cv(const char *s) { return s; }
template <typename T>
inline T cv(T v) { return v; }

template <typename... Args>
std::string string_format(const char *fmt, Args... args)
{
	char buf[512];
	snprintf(buf, sizeof(buf), fmt, cv(args)...);
	return std::string(buf);
}

template <typename... Args>
std::string stream_format(std::ostream &os, const char *fmt, Args... args)
{
	char buf[512];
	snprintf(buf, sizeof(buf), fmt, cv(args)...);
	os << buf;
	return std::string(buf);
}

class disasm_interface
{
public:
	struct data_buffer
	{
		virtual ~data_buffer() = default;
		virtual u8  r8 (offs_t pc) const = 0;
		virtual u16 r16(offs_t pc) const = 0;
		virtual u32 r32(offs_t pc) const = 0;
		virtual u64 r64(offs_t pc) const = 0;
	};

	virtual ~disasm_interface() = default;
	virtual u32 opcode_alignment() const = 0;
	virtual offs_t disassemble(std::ostream &stream, offs_t pc,
	                           const data_buffer &opcodes,
	                           const data_buffer &params) = 0;
};
} // namespace util

using namespace util;

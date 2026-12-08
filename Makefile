PYTHON ?= python3
ROM ?= roms/vcop2.zip

.PHONY: all analyze test oracle clean distclean

all: analyze

## analyze: ROM set -> verified source tree in build/src
analyze:
	$(PYTHON) tools/decompile.py --roms $(ROM)

## test: assert every parity claim in the README
test: oracle
	$(PYTHON) -m unittest discover -s tests -v

## oracle: build MAME's own i960 disassembler as the reference
oracle:
	g++ -O2 -std=c++17 -o tools/oracle/i960_oracle \
		tools/oracle/i960_oracle.cpp tools/oracle/upstream/i960dis.cpp

## tables: regenerate the instruction tables from the reference source
tables:
	$(PYTHON) tools/gen_tables.py tools/oracle/upstream/i960dis.cpp tools/i960_tables.py

clean:
	rm -rf build tools/__pycache__ tests/__pycache__ tools/oracle/i960_oracle

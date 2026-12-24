NAME ?= iz-aytishnika-v-santehniki
export NAME
PYTHON := $(if $(wildcard dist/venv/bin/python),dist/venv/bin/python,python3)

.PHONY: book-check book-stats book book-watch book-new books pdf selfpub print
book-check book-stats book book-watch book-new books selfpub print:
	@$(PYTHON) -B books/book.py $@
pdf: book

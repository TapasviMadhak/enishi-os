CC      ?= gcc
CFLAGS  ?= -O2 -Wall -Wextra -Wno-unused-parameter -pthread
PREFIX  ?= $(HOME)/.local/bin

PANEL_PKGS    = gtk4 gtk4-layer-shell-0 json-glib-1.0 gdk-pixbuf-2.0 gio-2.0 gio-unix-2.0 cairo
LAUNCHER_PKGS = gtk4 gtk4-layer-shell-0 json-glib-1.0 gdk-pixbuf-2.0 gio-2.0 gio-unix-2.0

.PHONY: all install clean

all: desktop-panel desktop-launcher

desktop-panel: desktop-panel.c
	$(CC) $(CFLAGS) $< $$(pkg-config --cflags --libs $(PANEL_PKGS)) -lm -o $@

desktop-launcher: desktop-launcher.c
	$(CC) $(CFLAGS) $< $$(pkg-config --cflags --libs $(LAUNCHER_PKGS)) -o $@

install: all
	install -Dm755 desktop-panel $(PREFIX)/desktop-panel
	install -Dm755 desktop-launcher $(PREFIX)/desktop-launcher

clean:
	rm -f desktop-panel desktop-launcher

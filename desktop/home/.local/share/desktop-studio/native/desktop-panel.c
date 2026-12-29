#define _GNU_SOURCE
#include <cairo.h>
#include <ctype.h>
#include <dirent.h>
#include <gdk-pixbuf/gdk-pixbuf.h>
#include <gio/gio.h>
#include <glib-unix.h>
#include <gtk/gtk.h>
#include <gtk4-layer-shell.h>
#include <json-glib/json-glib.h>
#include <math.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/statvfs.h>
#include <time.h>
#include <unistd.h>

/* ============================================================================
 * Shared helpers, CSS, paths, toggle
 * ========================================================================== */
static char *G_HOME = NULL;
static char *G_PIDF = NULL;
static char *G_CACHE_DIR = NULL;
static char *G_PANEL_NAME = NULL;
static GtkApplication *G_APP = NULL;
static GDBusConnection *G_SYS_BUS = NULL;
static GPtrArray *G_ON_CLOSE = NULL; /* void (*)(void) */
static gboolean G_CLOSING = FALSE;

static const char *BASE_CSS =
    "window.panel { background: transparent; }\n"
    ".backdrop { background: transparent; }\n"
    ".card {\n"
    "  background: alpha(@surface, 0.96); color: @on_surface;\n"
    "  border: 1px solid alpha(@outline_variant, 0.9); border-radius: 22px; padding: 18px;\n"
    "  font-family: \"Inter\", sans-serif; font-size: 13px;\n"
    "}\n"
    ".title { font-size: 16px; font-weight: 700; }\n"
    ".section { font-size: 10px; font-weight: 700; letter-spacing: 0.8px; color: @outline; margin-top: 4px; }\n"
    ".dim { color: @on_surface_variant; }\n"
    ".muted { color: @outline; }\n"
    ".accent { color: @primary; }\n"
    ".bigtime { font-size: 46px; font-weight: 800; color: @on_surface; font-family: \"Inter\", sans-serif; letter-spacing: -1px; }\n"
    ".bigdate { font-size: 15px; font-weight: 600; color: @primary; }\n"
    ".month { font-size: 15px; font-weight: 700; }\n"
    ".dayname { font-size: 11px; font-weight: 700; color: @outline; }\n"
    ".day { min-width: 38px; min-height: 34px; border-radius: 12px; font-weight: 600; }\n"
    ".day.other { color: alpha(@outline, 0.55); }\n"
    ".day.weekend { color: @tertiary; }\n"
    ".day.today { background: @primary; color: @on_primary; font-weight: 800; }\n"
    ".navbtn, .flat-btn { background: transparent; border: none; box-shadow: none; border-radius: 10px; min-height: 28px; padding: 2px 10px; color: @on_surface; }\n"
    ".glyph-btn { font-family: \"JetBrainsMono Nerd Font\"; font-size: 16px; }\n"
    ".navbtn:hover, .flat-btn:hover { background: alpha(@primary, 0.15); }\n"
    ".pillbtn { background: alpha(@primary, 0.16); color: @primary; border: none; box-shadow: none; border-radius: 99px; padding: 4px 14px; font-weight: 700; }\n"
    ".pillbtn:hover { background: @primary; color: @on_primary; }\n"
    ".pillbtn.danger { background: alpha(@error, 0.16); color: @error; }\n"
    ".pillbtn.danger:hover { background: @error; color: @on_error; }\n"
    ".row { background: alpha(@surface_container_high, 0.6); border-radius: 14px; padding: 6px 12px; }\n"
    ".row:hover { background: alpha(@surface_container_highest, 0.9); }\n"
    ".row.active { background: alpha(@primary, 0.14); }\n"
    ".icon { color: @primary; font-family: \"JetBrainsMono Nerd Font\"; font-size: 18px; min-width: 26px; }\n"
    ".stat { font-size: 12px; }\n"
    ".statval { font-weight: 700; font-family: \"JetBrainsMono Nerd Font\"; }\n"
    "levelbar trough { background: alpha(@surface_container_highest, 0.9); border-radius: 99px; min-height: 7px; border: none; }\n"
    "levelbar block.filled { background: @primary; border-radius: 99px; }\n"
    "levelbar block.empty { background: transparent; }\n"
    "levelbar.hot block.filled { background: @error; }\n"
    ".weather { background: alpha(@surface_container_high, 0.6); border-radius: 14px; padding: 10px 14px; }\n"
    ".sep { background: alpha(@outline_variant, 0.6); min-height: 1px; margin: 4px 0; }\n"
    "switch { background: @surface_container_highest; border-radius: 99px; }\n"
    "switch:checked { background: @primary; }\n"
    "switch slider { background: @on_surface; border-radius: 99px; }\n"
    ".psw { min-width: 44px; min-height: 24px; border-radius: 99px; background: @surface_container_highest; border: none; padding: 2px 3px; box-shadow: none; }\n"
    ".psw:checked { background: @primary; }\n"
    ".psw .knob { min-width: 18px; min-height: 18px; border-radius: 99px; background: @on_surface; }\n"
    ".psw:checked .knob { background: @on_primary; }\n"
    "entry { background: @surface_container_high; color: @on_surface; border-radius: 10px; border: 1px solid @outline_variant; padding: 4px 10px; }\n"
    "scale trough { background: @surface_container_highest; border-radius: 99px; min-height: 6px; }\n"
    "scale highlight { background: @primary; border-radius: 99px; }\n"
    "scale slider { background: @primary; border-radius: 99px; min-width: 16px; min-height: 16px; box-shadow: none; }\n"
    ".seg { background: alpha(@surface_container_high, 0.7); border-radius: 99px; padding: 3px; }\n"
    ".seg button { background: transparent; border: none; box-shadow: none; border-radius: 99px; padding: 4px 12px; color: @on_surface_variant; }\n"
    ".seg button.on { background: @primary; color: @on_primary; }\n"
    "scrolledwindow, viewport { background: transparent; }\n"
    ".art { border-radius: 16px; background: alpha(@surface_container_high, 0.8); }\n"
    ".songtitle { font-size: 16px; font-weight: 800; }\n"
    ".mediabtn { font-family: \"JetBrainsMono Nerd Font Propo\"; font-size: 18px; min-width: 40px; min-height: 40px; border-radius: 99px; color: @on_surface_variant; }\n"
    ".mediabtn.on { color: @primary; background: alpha(@primary, 0.15); }\n"
    ".playbtn { font-family: \"JetBrainsMono Nerd Font Propo\"; font-size: 22px; min-width: 52px; min-height: 52px; padding: 0; border-radius: 99px;"
    "           background: @primary; color: @on_primary; border: none; box-shadow: none; }\n"
    ".playbtn:hover { background: alpha(@primary, 0.85); }\n";

typedef void (*CloseFn)(void);

static void panel_quit(void) {
    if (G_CLOSING) return;
    G_CLOSING = TRUE;
    if (G_ON_CLOSE) {
        for (guint i = 0; i < G_ON_CLOSE->len; i++) {
            CloseFn fn = (CloseFn)g_ptr_array_index(G_ON_CLOSE, i);
            if (fn) fn();
        }
        g_ptr_array_set_size(G_ON_CLOSE, 0);
    }
    char *txt = NULL;
    if (G_PIDF && g_file_get_contents(G_PIDF, &txt, NULL, NULL)) {
        if (atoi(txt) == (int)getpid()) unlink(G_PIDF);
        g_free(txt);
    }
    if (G_APP) g_application_quit(G_APPLICATION(G_APP));
}

static gboolean on_sigterm(gpointer d) { panel_quit(); return G_SOURCE_REMOVE; }

static char *unichar_str(gunichar c) {
    char buf[8];
    int n = g_unichar_to_utf8(c, buf);
    buf[n] = '\0';
    return g_strdup(buf);
}

static char *replace_all(const char *src, const char *needle, const char *rep) {
    GString *s = g_string_new(NULL);
    const char *p = src;
    size_t nlen = strlen(needle);
    while (1) {
        const char *m = strstr(p, needle);
        if (!m) { g_string_append(s, p); break; }
        g_string_append_len(s, p, (gsize)(m - p));
        g_string_append(s, rep);
        p = m + nlen;
    }
    return g_string_free(s, FALSE);
}

static char *build_css(void) {
    GString *out = g_string_new(NULL);
    char *cpath = g_build_filename(G_HOME, ".config/waybar/colors.css", NULL);
    char *ctext = NULL;
    if (g_file_get_contents(cpath, &ctext, NULL, NULL) && ctext) {
        g_string_append(out, ctext);
        g_string_append_c(out, '\n');
        g_free(ctext);
    }
    g_free(cpath);
    char *css = g_strdup(BASE_CSS);
    char *fpath = g_build_filename(G_CACHE_DIR, "fonts.json", NULL);
    JsonParser *jp = json_parser_new();
    if (json_parser_load_from_file(jp, fpath, NULL)) {
        JsonObject *o = json_node_get_object(json_parser_get_root(jp));
        if (o) {
            const char *map[][2] = {
                {"ui",   "\"Inter\""},
                {"bar",  "\"JetBrainsMono Nerd Font Propo\""},
                {"icon", "\"JetBrainsMono Nerd Font\""},
            };
            for (int i = 0; i < 3; i++) {
                if (json_object_has_member(o, map[i][0])) {
                    char *q = g_strdup_printf("\"%s\"", json_object_get_string_member(o, map[i][0]));
                    char *t = replace_all(css, map[i][1], q);
                    g_free(css); css = t; g_free(q);
                }
            }
        }
    }
    g_object_unref(jp);
    g_free(fpath);
    g_string_append(out, css);
    g_free(css);
    return g_string_free(out, FALSE);
}

static gboolean cancel_cb(gpointer c) {
    g_cancellable_cancel(G_CANCELLABLE(c));
    return G_SOURCE_REMOVE;
}

static char *sh_run(const char *const *argv, int timeout_ms) {
    GSubprocess *proc = g_subprocess_newv(argv, G_SUBPROCESS_FLAGS_STDOUT_PIPE | G_SUBPROCESS_FLAGS_STDERR_SILENCE, NULL);
    if (!proc) return g_strdup("");
    GCancellable *c = NULL;
    guint tid = 0;
    if (timeout_ms > 0) {
        c = g_cancellable_new();
        tid = g_timeout_add((guint)timeout_ms, cancel_cb, c);
    }
    char *out = NULL;
    g_subprocess_communicate_utf8(proc, NULL, c, &out, NULL, NULL);
    if (tid) g_source_remove(tid);
    g_clear_object(&c);
    g_object_unref(proc);
    return out ? out : g_strdup("");
}

static void spawn_detached(const char *const *argv) {
    g_spawn_async(NULL, (char **)argv, NULL,
                  G_SPAWN_SEARCH_PATH | G_SPAWN_STDOUT_TO_DEV_NULL | G_SPAWN_STDERR_TO_DEV_NULL,
                  NULL, NULL, NULL, NULL);
}

static GDBusConnection *sys_bus(void) {
    if (!G_SYS_BUS) {
        G_SYS_BUS = g_bus_get_sync(G_BUS_TYPE_SYSTEM, NULL, NULL);
    }
    return G_SYS_BUS;
}

static GtkWidget *lbl(const char *text, const char *cls1, const char *cls2, float xalign) {
    GtkWidget *w = gtk_label_new(text ? text : "");
    gtk_label_set_xalign(GTK_LABEL(w), xalign);
    if (cls1) gtk_widget_add_css_class(w, cls1);
    if (cls2) gtk_widget_add_css_class(w, cls2);
    return w;
}

static GtkWidget *mk_box(GtkOrientation o, int spacing) {
    return gtk_box_new(o, spacing);
}

static void clear_box(GtkWidget *box) {
    GtkWidget *ch;
    while ((ch = gtk_widget_get_first_child(box)) != NULL) {
        gtk_box_remove(GTK_BOX(box), ch);
    }
}

static GtkWidget *mk_btn(const char *text, const char *cls1, const char *cls2, GCallback cb, gpointer data) {
    GtkWidget *b = gtk_button_new_with_label(text);
    if (cls1) gtk_widget_add_css_class(b, cls1);
    if (cls2) gtk_widget_add_css_class(b, cls2);
    if (cb) g_signal_connect(b, "clicked", cb, data);
    return b;
}

static char *read_file_trimmed(const char *path) {
    char *s = NULL;
    if (!g_file_get_contents(path, &s, NULL, NULL) || !s) return NULL;
    g_strstrip(s);
    return s;
}

static void bg_spawn(GThreadFunc fn, gpointer data) {
    GThread *t = g_thread_new("panel-bg", fn, data);
    g_thread_unref(t);
}

static int max_volume_setting(void) {
    char *path = g_build_filename(G_HOME, ".config/desktop-studio/settings.json", NULL);
    int v = 150;
    JsonParser *jp = json_parser_new();
    if (json_parser_load_from_file(jp, path, NULL)) {
        JsonObject *o = json_node_get_object(json_parser_get_root(jp));
        if (o && json_object_has_member(o, "sound")) {
            JsonObject *s = json_object_get_object_member(o, "sound");
            if (s && json_object_has_member(s, "max_volume")) {
                int mv = (int)json_object_get_int_member(s, "max_volume");
                if (mv >= 50 && mv <= 200) v = mv;
            }
        }
    }
    g_object_unref(jp);
    g_free(path);
    return v;
}

/* ============================================================================
 * 1. CALENDAR PANEL
 * ========================================================================== */
typedef struct {
    int y, m;
    GtkWidget *time_l, *date_l, *sub_l, *mlabel, *grid, *weather;
} CalPanel;

static CalPanel *G_CAL = NULL;

static int is_leap(int y) { return (y % 4 == 0 && y % 100 != 0) || (y % 400 == 0); }

static int days_in_month(int y, int m) {
    static const int d[] = {31,28,31,30,31,30,31,31,30,31,30,31};
    return (m == 2 && is_leap(y)) ? 29 : d[m - 1];
}

static int iso_weekday(int y, int m, int d) {
    struct tm t = {0};
    t.tm_year = y - 1900; t.tm_mon = m - 1; t.tm_mday = d;
    mktime(&t);
    return t.tm_wday == 0 ? 6 : t.tm_wday - 1; /* Mon=0..Sun=6 */
}

static void cal_draw(CalPanel *c) {
    GtkWidget *ch;
    while ((ch = gtk_widget_get_first_child(c->grid)) != NULL)
        gtk_grid_remove(GTK_GRID(c->grid), ch);

    struct tm mt = {0};
    mt.tm_year = c->y - 1900; mt.tm_mon = c->m - 1; mt.tm_mday = 1;
    mktime(&mt);
    char mbuf[64];
    strftime(mbuf, sizeof(mbuf), "%B %Y", &mt);
    gtk_label_set_text(GTK_LABEL(c->mlabel), mbuf);

    static const char *dn[] = {"Mo","Tu","We","Th","Fr","Sa","Su"};
    for (int i = 0; i < 7; i++)
        gtk_grid_attach(GTK_GRID(c->grid), lbl(dn[i], "dayname", NULL, 0.5f), i, 0, 1, 1);

    time_t now = time(NULL);
    struct tm *tn = localtime(&now);
    int ty = tn->tm_year + 1900, tm_m = tn->tm_mon + 1, td = tn->tm_mday;

    int first_wd = iso_weekday(c->y, c->m, 1);
    int py = c->m == 1 ? c->y - 1 : c->y;
    int pm = c->m == 1 ? 12 : c->m - 1;
    int pdim = days_in_month(py, pm);
    int dim = days_in_month(c->y, c->m);
    int ny = c->m == 12 ? c->y + 1 : c->y;
    int nm = c->m == 12 ? 1 : c->m + 1;

    for (int cell = 0; cell < 42; cell++) {
        int r = cell / 7 + 1, col = cell % 7;
        int dy, dm, dd;
        if (cell < first_wd) {
            dy = py; dm = pm; dd = pdim - first_wd + cell + 1;
        } else if (cell < first_wd + dim) {
            dy = c->y; dm = c->m; dd = cell - first_wd + 1;
        } else {
            dy = ny; dm = nm; dd = cell - first_wd - dim + 1;
        }
        char buf[8];
        snprintf(buf, sizeof(buf), "%d", dd);
        GtkWidget *w = lbl(buf, "day", NULL, 0.5f);
        if (dm != c->m) gtk_widget_add_css_class(w, "other");
        else if (col >= 5) gtk_widget_add_css_class(w, "weekend");
        if (dy == ty && dm == tm_m && dd == td) gtk_widget_add_css_class(w, "today");
        gtk_grid_attach(GTK_GRID(c->grid), w, col, r, 1, 1);
    }
}

static gboolean cal_tick(gpointer data) {
    CalPanel *c = data;
    time_t now = time(NULL);
    struct tm *t = localtime(&now);
    char b1[32], b2[96], b3[64], wk[8];
    strftime(b1, sizeof(b1), "%H:%M", t);
    strftime(b2, sizeof(b2), "%A, %-d %B %Y", t);
    strftime(wk, sizeof(wk), "%V", t);
    snprintf(b3, sizeof(b3), "Week %d  ·  Day %d of %d", atoi(wk), t->tm_yday + 1, 365 + is_leap(t->tm_year + 1900));
    gtk_label_set_text(GTK_LABEL(c->time_l), b1);
    gtk_label_set_text(GTK_LABEL(c->date_l), b2);
    gtk_label_set_text(GTK_LABEL(c->sub_l), b3);
    return G_SOURCE_CONTINUE;
}

static void cal_shift(CalPanel *c, int d) {
    c->m += d;
    if (c->m < 1) { c->m = 12; c->y--; }
    else if (c->m > 12) { c->m = 1; c->y++; }
    cal_draw(c);
}

static void on_cal_prev(GtkButton *b, gpointer d) { cal_shift(G_CAL, -1); }
static void on_cal_next(GtkButton *b, gpointer d) { cal_shift(G_CAL, 1); }
static void on_cal_today(GtkButton *b, gpointer d) {
    time_t now = time(NULL); struct tm *t = localtime(&now);
    G_CAL->y = t->tm_year + 1900; G_CAL->m = t->tm_mon + 1;
    cal_draw(G_CAL);
}
static gboolean on_cal_scroll(GtkEventControllerScroll *s, double dx, double dy, gpointer d) {
    cal_shift(G_CAL, dy > 0 ? 1 : -1);
    return TRUE;
}

static void cal_fill_weather(CalPanel *c) {
    char *path = g_build_filename(G_CACHE_DIR, "weather.json", NULL);
    JsonParser *jp = json_parser_new();
    gboolean ok = FALSE;
    if (json_parser_load_from_file(jp, path, NULL)) {
        JsonObject *root = json_node_get_object(json_parser_get_root(jp));
        if (root && json_object_has_member(root, "current_condition") &&
            json_object_has_member(root, "nearest_area") && json_object_has_member(root, "weather")) {
            JsonObject *cur = json_array_get_object_element(json_object_get_array_member(root, "current_condition"), 0);
            JsonObject *area = json_array_get_object_element(json_object_get_array_member(root, "nearest_area"), 0);
            const char *city = json_object_get_string_member(
                json_array_get_object_element(json_object_get_array_member(area, "areaName"), 0), "value");
            const char *temp = json_object_get_string_member(cur, "temp_C");
            const char *desc = json_object_get_string_member(
                json_array_get_object_element(json_object_get_array_member(cur, "weatherDesc"), 0), "value");
            char *hdr = g_strdup_printf("%s  ·  %s°C  %s", city, temp, desc);
            gtk_box_append(GTK_BOX(c->weather), lbl(hdr, "accent", NULL, 0));
            g_free(hdr);

            JsonArray *days = json_object_get_array_member(root, "weather");
            guint n = json_array_get_length(days);
            if (n > 3) n = 3;
            for (guint i = 0; i < n; i++) {
                JsonObject *day = json_array_get_object_element(days, i);
                const char *dstr = json_object_get_string_member(day, "date");
                struct tm dt = {0};
                int yy = 0, mm = 0, dd = 0;
                sscanf(dstr, "%d-%d-%d", &yy, &mm, &dd);
                dt.tm_year = yy - 1900; dt.tm_mon = mm - 1; dt.tm_mday = dd;
                mktime(&dt);
                char wday[32];
                strftime(wday, sizeof(wday), "%A", &dt);
                JsonObject *h4 = json_array_get_object_element(json_object_get_array_member(day, "hourly"), 4);
                const char *ddesc = json_object_get_string_member(
                    json_array_get_object_element(json_object_get_array_member(h4, "weatherDesc"), 0), "value");
                char *rng = g_strdup_printf("%s° / %s°",
                    json_object_get_string_member(day, "mintempC"),
                    json_object_get_string_member(day, "maxtempC"));
                GtkWidget *row = mk_box(GTK_ORIENTATION_HORIZONTAL, 8);
                GtkWidget *wl = lbl(wday, NULL, NULL, 0);
                gtk_widget_set_hexpand(wl, TRUE);
                gtk_box_append(GTK_BOX(row), wl);
                gtk_box_append(GTK_BOX(row), lbl(ddesc, "dim", NULL, 0));
                gtk_box_append(GTK_BOX(row), lbl(rng, "statval", NULL, 0));
                gtk_box_append(GTK_BOX(c->weather), row);
                g_free(rng);
            }
            ok = TRUE;
        }
    }
    if (!ok) gtk_widget_set_visible(c->weather, FALSE);
    g_object_unref(jp);
    g_free(path);
}

static GtkWidget *build_calendar(int *out_width, gboolean *out_center) {
    *out_width = 380; *out_center = TRUE;
    CalPanel *c = g_new0(CalPanel, 1);
    G_CAL = c;
    time_t now = time(NULL); struct tm *t = localtime(&now);
    c->y = t->tm_year + 1900; c->m = t->tm_mon + 1;

    GtkWidget *root = mk_box(GTK_ORIENTATION_VERTICAL, 12);
    c->time_l = lbl("", "bigtime", NULL, 0);
    c->date_l = lbl("", "bigdate", NULL, 0);
    c->sub_l  = lbl("", "dim", NULL, 0);
    gtk_box_append(GTK_BOX(root), c->time_l);
    gtk_box_append(GTK_BOX(root), c->date_l);
    gtk_box_append(GTK_BOX(root), c->sub_l);
    GtkWidget *sep = gtk_separator_new(GTK_ORIENTATION_HORIZONTAL);
    gtk_widget_add_css_class(sep, "sep");
    gtk_box_append(GTK_BOX(root), sep);

    GtkWidget *nav = mk_box(GTK_ORIENTATION_HORIZONTAL, 4);
    c->mlabel = lbl("", "month", NULL, 0);
    gtk_widget_set_hexpand(c->mlabel, TRUE);
    gtk_box_append(GTK_BOX(nav), c->mlabel);
    gtk_box_append(GTK_BOX(nav), mk_btn("Today", "pillbtn", NULL, G_CALLBACK(on_cal_today), NULL));
    gtk_box_append(GTK_BOX(nav), mk_btn("‹", "navbtn", NULL, G_CALLBACK(on_cal_prev), NULL));
    gtk_box_append(GTK_BOX(nav), mk_btn("›", "navbtn", NULL, G_CALLBACK(on_cal_next), NULL));
    gtk_box_append(GTK_BOX(root), nav);

    c->grid = gtk_grid_new();
    gtk_grid_set_column_spacing(GTK_GRID(c->grid), 4);
    gtk_grid_set_row_spacing(GTK_GRID(c->grid), 4);
    gtk_grid_set_column_homogeneous(GTK_GRID(c->grid), TRUE);
    GtkEventController *sc = gtk_event_controller_scroll_new(GTK_EVENT_CONTROLLER_SCROLL_VERTICAL);
    g_signal_connect(sc, "scroll", G_CALLBACK(on_cal_scroll), NULL);
    gtk_widget_add_controller(c->grid, sc);
    gtk_box_append(GTK_BOX(root), c->grid);

    c->weather = mk_box(GTK_ORIENTATION_VERTICAL, 4);
    gtk_widget_add_css_class(c->weather, "weather");
    gtk_box_append(GTK_BOX(root), c->weather);

    cal_tick(c);
    g_timeout_add_seconds(1, cal_tick, c);
    cal_draw(c);
    cal_fill_weather(c);
    return root;
}

/* ============================================================================
 * 2. SYSTEM PANEL (pure /proc + /sys + statvfs + in-process D-Bus!)
 * ========================================================================== */
static const char *PROTECTED_NAMES[] = {
    "Hyprland","start-hyprland","systemd","(sd-pam)","uwsm","waybar","swaync","hypridle",
    "swayosd-server","awww-daemon","Xwayland","pipewire","pipewire-pulse","wireplumber",
    "dconf-service","hyprpolkitagent","gnome-keyring-daemon","xdg-permission-store",
    "at-spi-bus-launcher","at-spi2-registryd","sh","bash","zsh","fish","python3","wl-paste",
    "cliphist","gvfsd","fusermount3","ssh-agent","gpg-agent","mpvpaper","desktop-panel", NULL
};

static gboolean is_protected(const char *name) {
    if (!name) return TRUE;
    for (int i = 0; PROTECTED_NAMES[i]; i++)
        if (strcmp(name, PROTECTED_NAMES[i]) == 0) return TRUE;
    return g_str_has_prefix(name, "dbus") || g_str_has_prefix(name, "xdg-") ||
           g_str_has_prefix(name, "gvfs") || g_str_has_prefix(name, "kworker") ||
           g_str_has_prefix(name, "at-spi");
}

typedef struct {
    int pid;
    char name[32];
    unsigned long long ticks;
    unsigned long long rss;
} ProcSample;

typedef struct {
    char name[32];
    double cpu;
    unsigned long long mem;
    GArray *pids; /* int */
} AppAgg;

typedef struct {
    GtkWidget *uptime, *spark, *procs;
    GtkWidget *bar[6], *val[6]; /* cpu, ram, swap, disk, temp, bat */
    GtkWidget *ppbtn[3];        /* power-saver, balanced, performance */
    GtkWidget *sortbtn[2];      /* cpu, mem */
    char       sort[8];
    double     spark_vals[40];
    unsigned long long prev_tot, prev_idle;
    gint64     prev_us;
    GHashTable *prev_procs;     /* pid -> ProcSample* */
    long       page_size;
    long       clk_tck;
    int        ncpu;
} SysPanel;

static SysPanel *G_SYS = NULL;
static const char *PROFILES[3] = {"power-saver", "balanced", "performance"};

static void spark_draw(GtkDrawingArea *area, cairo_t *cr, int w, int h, gpointer data) {
    SysPanel *s = data;
    GdkRGBA rgba;
    gtk_widget_get_color(GTK_WIDGET(area), &rgba);
    cairo_set_source_rgba(cr, rgba.red, rgba.green, rgba.blue, 0.18);
    cairo_move_to(cr, 0, h);
    for (int i = 0; i < 40; i++)
        cairo_line_to(cr, (double)i * w / 39.0, h - s->spark_vals[i] / 100.0 * (h - 2));
    cairo_line_to(cr, w, h);
    cairo_close_path(cr);
    cairo_fill(cr);

    cairo_set_source_rgba(cr, rgba.red, rgba.green, rgba.blue, 1.0);
    cairo_set_line_width(cr, 2.0);
    for (int i = 0; i < 40; i++) {
        double x = (double)i * w / 39.0;
        double y = h - s->spark_vals[i] / 100.0 * (h - 2);
        if (i == 0) cairo_move_to(cr, x, y);
        else cairo_line_to(cr, x, y);
    }
    cairo_stroke(cr);
}

static void sys_read_cpu(unsigned long long *tot, unsigned long long *idle) {
    FILE *f = fopen("/proc/stat", "r");
    *tot = 0; *idle = 0;
    if (!f) return;
    unsigned long long v[10] = {0};
    if (fscanf(f, "cpu %llu %llu %llu %llu %llu %llu %llu %llu",
               &v[0],&v[1],&v[2],&v[3],&v[4],&v[5],&v[6],&v[7]) >= 4) {
        for (int i = 0; i < 8; i++) *tot += v[i];
        *idle = v[3] + v[4];
    }
    fclose(f);
}

static void sys_set_bar(SysPanel *s, int idx, double pct, const char *text, gboolean hot) {
    if (pct < 0) pct = 0;
    if (pct > 100) pct = 100;
    gtk_level_bar_set_value(GTK_LEVEL_BAR(s->bar[idx]), pct);
    if (hot) gtk_widget_add_css_class(s->bar[idx], "hot");
    else gtk_widget_remove_css_class(s->bar[idx], "hot");
    gtk_label_set_text(GTK_LABEL(s->val[idx]), text);
}

static int cmp_agg_cpu(const void *a, const void *b) {
    const AppAgg *aa = *(const AppAgg *const *)a, *bb = *(const AppAgg *const *)b;
    if (bb->cpu > aa->cpu) return 1;
    if (bb->cpu < aa->cpu) return -1;
    return (bb->mem > aa->mem) - (bb->mem < aa->mem);
}

static int cmp_agg_mem(const void *a, const void *b) {
    const AppAgg *aa = *(const AppAgg *const *)a, *bb = *(const AppAgg *const *)b;
    return (bb->mem > aa->mem) - (bb->mem < aa->mem);
}

typedef struct { GArray *pids; char *name; } KillCtx;

static gboolean kill_followup(gpointer data) {
    KillCtx *kc = data;
    for (guint i = 0; i < kc->pids->len; i++) {
        int pid = g_array_index(kc->pids, int, i);
        if (kill(pid, 0) == 0) kill(pid, SIGKILL);
    }
    const char *argv[] = {"notify-send", "-i", "process-stop", "Task ended", kc->name, NULL};
    spawn_detached(argv);
    g_array_free(kc->pids, TRUE);
    g_free(kc->name);
    g_free(kc);
    return G_SOURCE_REMOVE;
}

static void on_kill_app(GtkButton *b, gpointer data) {
    KillCtx *orig = data;
    for (guint i = 0; i < orig->pids->len; i++)
        kill(g_array_index(orig->pids, int, i), SIGTERM);
    KillCtx *kc = g_new(KillCtx, 1);
    kc->pids = g_array_ref(orig->pids);
    kc->name = g_strdup(orig->name);
    g_timeout_add(2500, kill_followup, kc);
}

static void kill_ctx_free(gpointer data) {
    KillCtx *kc = data;
    g_array_unref(kc->pids);
    g_free(kc->name);
    g_free(kc);
}

static void agg_free(gpointer p) {
    AppAgg *a = p;
    if (a) { g_array_unref(a->pids); g_free(a); }
}

static gboolean sys_update(gpointer data) {
    SysPanel *s = data;
    gint64 now_us = g_get_monotonic_time();
    double elapsed = (now_us - s->prev_us) / 1e6;
    if (elapsed < 0.05) elapsed = 0.05;
    s->prev_us = now_us;

    unsigned long long tot, idle;
    sys_read_cpu(&tot, &idle);
    double cpu = 0.0;
    if (tot > s->prev_tot) {
        cpu = (1.0 - (double)(idle - s->prev_idle) / (double)(tot - s->prev_tot)) * 100.0;
        if (cpu < 0) cpu = 0;
        if (cpu > 100) cpu = 100;
    }
    s->prev_tot = tot; s->prev_idle = idle;
    memmove(&s->spark_vals[0], &s->spark_vals[1], 39 * sizeof(double));
    s->spark_vals[39] = cpu;
    gtk_widget_queue_draw(s->spark);

    char buf[64];
    char *freq_s = read_file_trimmed("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq");
    if (freq_s && *freq_s) snprintf(buf, sizeof(buf), "%4.0f%%  %.1fGHz", cpu, atof(freq_s) / 1e6);
    else snprintf(buf, sizeof(buf), "%.0f%%", cpu);
    g_free(freq_s);
    sys_set_bar(s, 0, cpu, buf, cpu > 85);

    /* meminfo */
    unsigned long long mt = 1, ma = 0, st = 0, sf = 0;
    FILE *mf = fopen("/proc/meminfo", "r");
    if (mf) {
        char key[64]; unsigned long long val;
        while (fscanf(mf, "%63s %llu kB\n", key, &val) == 2) {
            if (strcmp(key, "MemTotal:") == 0) mt = val * 1024ULL;
            else if (strcmp(key, "MemAvailable:") == 0) ma = val * 1024ULL;
            else if (strcmp(key, "SwapTotal:") == 0) st = val * 1024ULL;
            else if (strcmp(key, "SwapFree:") == 0) sf = val * 1024ULL;
        }
        fclose(mf);
    }
    double mu = (double)(mt > ma ? mt - ma : 0);
    double mpct = mu * 100.0 / (double)mt;
    snprintf(buf, sizeof(buf), "%.1f/%.0f GB", mu / (double)(1ULL<<30), (double)mt / (double)(1ULL<<30));
    sys_set_bar(s, 1, mpct, buf, mpct > 90);
    double su = (double)(st > sf ? st - sf : 0);
    double spct = st ? su * 100.0 / (double)st : 0.0;
    snprintf(buf, sizeof(buf), "%.1f/%.0f GB", su / (double)(1ULL<<30), (double)st / (double)(1ULL<<30));
    sys_set_bar(s, 2, spct, buf, FALSE);

    /* disk */
    struct statvfs vfs;
    if (statvfs("/", &vfs) == 0 && vfs.f_blocks > 0) {
        double dt = (double)vfs.f_blocks * vfs.f_frsize;
        double du = dt - (double)vfs.f_bavail * vfs.f_frsize;
        double dp = du * 100.0 / dt;
        snprintf(buf, sizeof(buf), "%.0f/%.0f GB", du / (double)(1ULL<<30), dt / (double)(1ULL<<30));
        sys_set_bar(s, 3, dp, buf, dp > 90);
    }

    /* CPU temperature (Intel coretemp, AMD k10temp/zenpower, generic fallback) */
    double temp = -1;
    DIR *hd = opendir("/sys/devices/platform/coretemp.0/hwmon");
    if (hd) {
        struct dirent *de;
        while ((de = readdir(hd)) != NULL) {
            if (de->d_name[0] == '.') continue;
            char *tp = g_strdup_printf("/sys/devices/platform/coretemp.0/hwmon/%s/temp1_input", de->d_name);
            char *tv = read_file_trimmed(tp);
            g_free(tp);
            if (tv && *tv) { temp = atof(tv) / 1000.0; g_free(tv); break; }
            g_free(tv);
        }
        closedir(hd);
    }
    if (temp < 0) {
        DIR *hc = opendir("/sys/class/hwmon");
        if (hc) {
            struct dirent *de;
            while ((de = readdir(hc)) != NULL) {
                if (de->d_name[0] == '.') continue;
                char *np = g_strdup_printf("/sys/class/hwmon/%s/name", de->d_name);
                char *nm = read_file_trimmed(np); g_free(np);
                if (nm && (strcmp(nm, "coretemp") == 0 || strcmp(nm, "k10temp") == 0 ||
                           strcmp(nm, "zenpower") == 0 || strcmp(nm, "cpu_thermal") == 0)) {
                    char *tp = g_strdup_printf("/sys/class/hwmon/%s/temp1_input", de->d_name);
                    char *tv = read_file_trimmed(tp); g_free(tp);
                    if (tv && *tv) { temp = atof(tv) / 1000.0; g_free(tv); g_free(nm); break; }
                    g_free(tv);
                }
                g_free(nm);
            }
            closedir(hc);
        }
    }
    if (temp >= 0) {
        snprintf(buf, sizeof(buf), "%.0f°C", temp);
        sys_set_bar(s, 4, temp, buf, temp > 85);
    } else sys_set_bar(s, 4, 0, "n/a", FALSE);

    /* battery (any Battery entry in /sys/class/power_supply) */
    gboolean found_bat = FALSE;
    DIR *bsd = opendir("/sys/class/power_supply");
    if (bsd) {
        struct dirent *de;
        while ((de = readdir(bsd)) != NULL) {
            if (de->d_name[0] == '.') continue;
            char *typ_p = g_strdup_printf("/sys/class/power_supply/%s/type", de->d_name);
            char *typ = read_file_trimmed(typ_p); g_free(typ_p);
            if (!typ || strcmp(typ, "Battery") != 0) { g_free(typ); continue; }
            g_free(typ);
            char *cp = g_strdup_printf("/sys/class/power_supply/%s/capacity", de->d_name);
            char *cv = read_file_trimmed(cp); g_free(cp);
            if (!cv) continue;
            char *sp = g_strdup_printf("/sys/class/power_supply/%s/status", de->d_name);
            char *sv = read_file_trimmed(sp); g_free(sp);
            double bp = atof(cv);
            gboolean plugged = sv && (strcmp(sv, "Charging") == 0 || strcmp(sv, "Full") == 0 || strcmp(sv, "Not charging") == 0);
            snprintf(buf, sizeof(buf), "%.0f%% %s", bp, plugged ? "charging" : "");
            buf[13] = '\0';
            sys_set_bar(s, 5, bp, buf, bp < 15 && !plugged);
            g_free(cv); g_free(sv);
            found_bat = TRUE;
            break;
        }
        closedir(bsd);
    }
    if (!found_bat) sys_set_bar(s, 5, 0, "n/a", FALSE);

    /* uptime */
    char *upv = read_file_trimmed("/proc/uptime");
    if (upv) {
        int ups = (int)atof(upv);
        snprintf(buf, sizeof(buf), "up %dh %dm", ups / 3600, (ups % 3600) / 60);
        gtk_label_set_text(GTK_LABEL(s->uptime), buf);
        g_free(upv);
    }

    /* single-pass /proc scan */
    uid_t myuid = getuid();
    pid_t me = getpid();
    double denom = elapsed * (double)s->clk_tck;
    GHashTable *cur_procs = g_hash_table_new_full(g_direct_hash, g_direct_equal, NULL, g_free);
    GHashTable *apps = g_hash_table_new_full(g_str_hash, g_str_equal, NULL, agg_free);

    DIR *pd = opendir("/proc");
    if (pd) {
        struct dirent *de;
        char path[64], line[512];
        while ((de = readdir(pd)) != NULL) {
            if (!isdigit((unsigned char)de->d_name[0])) continue;
            int pid = atoi(de->d_name);
            if (pid == me) continue;
            snprintf(path, sizeof(path), "/proc/%d", pid);
            struct stat stbuf;
            if (stat(path, &stbuf) != 0 || stbuf.st_uid != myuid) continue;
            snprintf(path, sizeof(path), "/proc/%d/stat", pid);
            FILE *pf = fopen(path, "r");
            if (!pf) continue;
            size_t nr = fread(line, 1, sizeof(line) - 1, pf);
            fclose(pf);
            if (nr == 0) continue;
            line[nr] = '\0';
            char *lp = strchr(line, '('), *rp = strrchr(line, ')');
            if (!lp || !rp || rp <= lp) continue;
            char name[32];
            size_t nlen = (size_t)(rp - lp - 1);
            if (nlen >= sizeof(name)) nlen = sizeof(name) - 1;
            memcpy(name, lp + 1, nlen);
            name[nlen] = '\0';
            if (is_protected(name)) continue;

            /* fields after ') ': index 11=utime, 12=stime, 21=rss */
            char *p = rp + 2;
            unsigned long long ut = 0, stt = 0, rss_pages = 0;
            for (int fidx = 0; fidx <= 21 && *p; fidx++) {
                while (*p == ' ') p++;
                if (fidx == 11) ut = strtoull(p, NULL, 10);
                else if (fidx == 12) stt = strtoull(p, NULL, 10);
                else if (fidx == 21) rss_pages = strtoull(p, NULL, 10);
                while (*p && *p != ' ') p++;
            }
            ProcSample *ps = g_new0(ProcSample, 1);
            ps->pid = pid;
            memcpy(ps->name, name, nlen + 1);
            ps->ticks = ut + stt;
            ps->rss = rss_pages * (unsigned long long)s->page_size;

            double pct = 0.0;
            ProcSample *prev = s->prev_procs ? g_hash_table_lookup(s->prev_procs, GINT_TO_POINTER(pid)) : NULL;
            if (prev && strcmp(prev->name, ps->name) == 0 && ps->ticks >= prev->ticks)
                pct = (double)(ps->ticks - prev->ticks) / denom * 100.0;
            g_hash_table_insert(cur_procs, GINT_TO_POINTER(pid), ps);

            AppAgg *agg = g_hash_table_lookup(apps, ps->name);
            if (!agg) {
                agg = g_new0(AppAgg, 1);
                memcpy(agg->name, ps->name, nlen + 1);
                agg->pids = g_array_new(FALSE, FALSE, sizeof(int));
                g_hash_table_insert(apps, agg->name, agg);
            }
            agg->cpu += pct;
            agg->mem += ps->rss;
            g_array_append_val(agg->pids, pid);
        }
        closedir(pd);
    }
    if (s->prev_procs) g_hash_table_destroy(s->prev_procs);
    s->prev_procs = cur_procs;

    GPtrArray *list = g_ptr_array_new();
    GHashTableIter it; gpointer k, v;
    g_hash_table_iter_init(&it, apps);
    while (g_hash_table_iter_next(&it, &k, &v)) g_ptr_array_add(list, v);
    g_ptr_array_sort(list, strcmp(s->sort, "mem") == 0 ? cmp_agg_mem : cmp_agg_cpu);

    clear_box(s->procs);
    guint limit = list->len < 6 ? list->len : 6;
    for (guint i = 0; i < limit; i++) {
        AppAgg *a = g_ptr_array_index(list, i);
        GtkWidget *row = mk_box(GTK_ORIENTATION_HORIZONTAL, 10);
        gtk_widget_add_css_class(row, "row");
        GtkWidget *nl = lbl(a->name, NULL, NULL, 0);
        gtk_widget_set_hexpand(nl, TRUE);
        gtk_label_set_ellipsize(GTK_LABEL(nl), PANGO_ELLIPSIZE_END);
        gtk_label_set_max_width_chars(GTK_LABEL(nl), 20);
        gtk_box_append(GTK_BOX(row), nl);
        if (a->pids->len > 1) {
            snprintf(buf, sizeof(buf), "×%u", a->pids->len);
            gtk_box_append(GTK_BOX(row), lbl(buf, "muted", NULL, 0));
        }
        snprintf(buf, sizeof(buf), "%4.1f%%", a->cpu / (double)s->ncpu);
        GtkWidget *cl = lbl(buf, "statval", NULL, 1);
        gtk_label_set_width_chars(GTK_LABEL(cl), 6);
        gtk_box_append(GTK_BOX(row), cl);
        snprintf(buf, sizeof(buf), "%5.0f MB", (double)a->mem / (double)(1ULL<<20));
        GtkWidget *ml = lbl(buf, "statval", NULL, 1);
        gtk_label_set_width_chars(GTK_LABEL(ml), 8);
        gtk_box_append(GTK_BOX(row), ml);

        KillCtx *kc = g_new(KillCtx, 1);
        kc->pids = g_array_ref(a->pids);
        kc->name = g_strdup(a->name);
        GtkWidget *kb = mk_btn("×", "pillbtn", "danger", G_CALLBACK(on_kill_app), kc);
        g_object_set_data_full(G_OBJECT(kb), "kill-ctx", kc, kill_ctx_free);
        char tip[64]; snprintf(tip, sizeof(tip), "End %s", a->name);
        gtk_widget_set_tooltip_text(kb, tip);
        gtk_box_append(GTK_BOX(row), kb);
        gtk_box_append(GTK_BOX(s->procs), row);
    }
    g_ptr_array_free(list, TRUE);
    g_hash_table_destroy(apps);
    return G_SOURCE_CONTINUE;
}

static gboolean sys_update_once(gpointer data) { sys_update(data); return G_SOURCE_REMOVE; }

static void sys_mark_profile(SysPanel *s, const char *prof) {
    for (int i = 0; i < 3; i++) {
        if (prof && strcmp(PROFILES[i], prof) == 0) gtk_widget_add_css_class(s->ppbtn[i], "on");
        else gtk_widget_remove_css_class(s->ppbtn[i], "on");
    }
}

static gboolean sys_profile_ui(gpointer data) {
    char *prof = data;
    sys_mark_profile(G_SYS, prof);
    g_free(prof);
    return G_SOURCE_REMOVE;
}

static gpointer sys_fetch_profile_bg(gpointer data) {
    char *prof = NULL;
    GDBusConnection *bus = sys_bus();
    if (bus) {
        GVariant *res = g_dbus_connection_call_sync(
            bus, "net.hadess.PowerProfiles", "/net/hadess/PowerProfiles",
            "org.freedesktop.DBus.Properties", "Get",
            g_variant_new("(ss)", "net.hadess.PowerProfiles", "ActiveProfile"),
            G_VARIANT_TYPE("(v)"), G_DBUS_CALL_FLAGS_NONE, 800, NULL, NULL);
        if (res) {
            GVariant *inner = NULL;
            g_variant_get(res, "(v)", &inner);
            if (inner) { prof = g_strdup(g_variant_get_string(inner, NULL)); g_variant_unref(inner); }
            g_variant_unref(res);
        }
    }
    if (prof) g_idle_add(sys_profile_ui, prof);
    return NULL;
}

static gpointer sys_set_profile_bg(gpointer data) {
    char *prof = data;
    GDBusConnection *bus = sys_bus();
    if (bus) {
        GVariant *r = g_dbus_connection_call_sync(
            bus, "net.hadess.PowerProfiles", "/net/hadess/PowerProfiles",
            "org.freedesktop.DBus.Properties", "Set",
            g_variant_new("(ssv)", "net.hadess.PowerProfiles", "ActiveProfile", g_variant_new_string(prof)),
            NULL, G_DBUS_CALL_FLAGS_NONE, 1000, NULL, NULL);
        if (r) g_variant_unref(r);
    }
    g_free(prof);
    sys_fetch_profile_bg(NULL);
    return NULL;
}

static void on_profile_click(GtkButton *b, gpointer data) {
    const char *prof = data;
    sys_mark_profile(G_SYS, prof);
    bg_spawn(sys_set_profile_bg, g_strdup(prof));
}

static void on_sort_click(GtkButton *b, gpointer data) {
    const char *k = data;
    g_strlcpy(G_SYS->sort, k, sizeof(G_SYS->sort));
    for (int i = 0; i < 2; i++) {
        const char *sk = (i == 0) ? "cpu" : "mem";
        if (strcmp(sk, k) == 0) gtk_widget_add_css_class(G_SYS->sortbtn[i], "on");
        else gtk_widget_remove_css_class(G_SYS->sortbtn[i], "on");
    }
}

static void on_mission_center(GtkButton *b, gpointer d) {
    const char *argv[] = {"uwsm", "app", "--", "missioncenter", NULL};
    spawn_detached(argv);
    panel_quit();
}

static GtkWidget *build_system(int *out_width, gboolean *out_center) {
    *out_width = 430; *out_center = FALSE;
    SysPanel *s = g_new0(SysPanel, 1);
    G_SYS = s;
    g_strlcpy(s->sort, "cpu", sizeof(s->sort));
    s->page_size = sysconf(_SC_PAGESIZE);
    s->clk_tck = sysconf(_SC_CLK_TCK);
    s->ncpu = (int)sysconf(_SC_NPROCESSORS_ONLN);
    if (s->ncpu < 1) s->ncpu = 1;
    sys_read_cpu(&s->prev_tot, &s->prev_idle);
    s->prev_us = g_get_monotonic_time();

    GtkWidget *root = mk_box(GTK_ORIENTATION_VERTICAL, 10);
    GtkWidget *head = mk_box(GTK_ORIENTATION_HORIZONTAL, 8);
    char *ic = unichar_str(0xF0EE0);
    gtk_box_append(GTK_BOX(head), lbl(ic, "icon", NULL, 0)); g_free(ic);
    GtkWidget *tl = lbl("System", "title", NULL, 0);
    gtk_widget_set_hexpand(tl, TRUE);
    gtk_box_append(GTK_BOX(head), tl);
    s->uptime = lbl("", "dim", NULL, 1);
    gtk_box_append(GTK_BOX(head), s->uptime);
    gtk_box_append(GTK_BOX(root), head);

    s->spark = gtk_drawing_area_new();
    gtk_drawing_area_set_content_height(GTK_DRAWING_AREA(s->spark), 46);
    gtk_widget_set_hexpand(s->spark, TRUE);
    gtk_widget_add_css_class(s->spark, "accent");
    gtk_drawing_area_set_draw_func(GTK_DRAWING_AREA(s->spark), spark_draw, s, NULL);
    gtk_box_append(GTK_BOX(root), s->spark);

    static const char *names[6] = {"CPU","Memory","Swap","Disk /","Temperature","Battery"};
    for (int i = 0; i < 6; i++) {
        GtkWidget *row = mk_box(GTK_ORIENTATION_HORIZONTAL, 10);
        GtkWidget *nl = lbl(names[i], "stat", NULL, 0);
        gtk_label_set_width_chars(GTK_LABEL(nl), 11);
        gtk_box_append(GTK_BOX(row), nl);
        s->bar[i] = gtk_level_bar_new_for_interval(0, 100);
        gtk_widget_set_hexpand(s->bar[i], TRUE);
        gtk_widget_set_valign(s->bar[i], GTK_ALIGN_CENTER);
        gtk_box_append(GTK_BOX(row), s->bar[i]);
        s->val[i] = lbl("", "statval", NULL, 1);
        gtk_label_set_width_chars(GTK_LABEL(s->val[i]), 13);
        gtk_box_append(GTK_BOX(row), s->val[i]);
        gtk_box_append(GTK_BOX(root), row);
    }

    GtkWidget *pp = mk_box(GTK_ORIENTATION_HORIZONTAL, 8);
    GtkWidget *ppl = lbl("Power mode", "stat", NULL, 0);
    gtk_widget_set_hexpand(ppl, TRUE);
    gtk_box_append(GTK_BOX(pp), ppl);
    GtkWidget *seg = mk_box(GTK_ORIENTATION_HORIZONTAL, 2);
    gtk_widget_add_css_class(seg, "seg");
    static const char *plbls[3] = {"Saver","Balanced","Performance"};
    for (int i = 0; i < 3; i++) {
        s->ppbtn[i] = mk_btn(plbls[i], NULL, NULL, G_CALLBACK(on_profile_click), (gpointer)PROFILES[i]);
        gtk_box_append(GTK_BOX(seg), s->ppbtn[i]);
    }
    gtk_box_append(GTK_BOX(pp), seg);
    gtk_box_append(GTK_BOX(root), pp);

    GtkWidget *sep = gtk_separator_new(GTK_ORIENTATION_HORIZONTAL);
    gtk_widget_add_css_class(sep, "sep");
    gtk_box_append(GTK_BOX(root), sep);

    GtkWidget *th = mk_box(GTK_ORIENTATION_HORIZONTAL, 8);
    GtkWidget *ttl = lbl("Top apps", "title", NULL, 0);
    gtk_widget_set_hexpand(ttl, TRUE);
    gtk_box_append(GTK_BOX(th), ttl);
    GtkWidget *sseg = mk_box(GTK_ORIENTATION_HORIZONTAL, 2);
    gtk_widget_add_css_class(sseg, "seg");
    s->sortbtn[0] = mk_btn("CPU", "on", NULL, G_CALLBACK(on_sort_click), "cpu");
    s->sortbtn[1] = mk_btn("Memory", NULL, NULL, G_CALLBACK(on_sort_click), "mem");
    gtk_box_append(GTK_BOX(sseg), s->sortbtn[0]);
    gtk_box_append(GTK_BOX(sseg), s->sortbtn[1]);
    gtk_box_append(GTK_BOX(th), sseg);
    gtk_box_append(GTK_BOX(root), th);

    s->procs = mk_box(GTK_ORIENTATION_VERTICAL, 4);
    gtk_box_append(GTK_BOX(root), s->procs);

    GtkWidget *foot = mk_box(GTK_ORIENTATION_HORIZONTAL, 8);
    GtkWidget *fl = lbl("× ends an app (all its processes)", "muted", NULL, 0);
    gtk_widget_set_hexpand(fl, TRUE);
    gtk_box_append(GTK_BOX(foot), fl);
    gtk_box_append(GTK_BOX(foot), mk_btn("Mission Center", "pillbtn", NULL, G_CALLBACK(on_mission_center), NULL));
    gtk_box_append(GTK_BOX(root), foot);

    bg_spawn(sys_fetch_profile_bg, NULL);
    g_idle_add(sys_update_once, s);
    g_timeout_add(700, sys_update_once, s);
    g_timeout_add_seconds(2, sys_update, s);
    return root;
}

/* ============================================================================
 * 3. AUDIO PANEL (async pactl load, instant open)
 * ========================================================================== */
typedef struct {
    char *name;
    char *nice;
} AudioDev;

typedef struct {
    GtkWidget *out_scale, *out_val, *out_mute;
    GtkWidget *in_scale,  *in_val,  *in_mute;
    GtkWidget *sinks_box;
    gboolean   lock_out, lock_in;
} AudioPanel;

static AudioPanel *G_AUD = NULL;

typedef struct {
    int out_vol, in_vol;
    gboolean out_muted, in_muted;
    char *def_sink;
    GPtrArray *sinks; /* AudioDev* */
} AudioSnap;

static void audiodev_free(gpointer p) { AudioDev *d = p; if (d) { g_free(d->name); g_free(d->nice); g_free(d); } }

static int parse_pct(const char *s) {
    if (!s) return 0;
    const char *p = strchr(s, '%');
    if (!p) return 0;
    const char *q = p;
    while (q > s && isdigit((unsigned char)q[-1])) q--;
    return atoi(q);
}

static char *friendly_audio_name(const char *desc) {
    if (!desc) return g_strdup("");
    char *nice = NULL;
    if (strstr(desc, "Chipset") || strstr(desc, "HD Audio") || strstr(desc, "Built-in")) {
        if (strstr(desc, "Speaker")) nice = g_strdup("Laptop speakers");
        else if (strstr(desc, "Headphone")) nice = g_strdup("Headphone jack");
        else if (strstr(desc, "HDMI") || strstr(desc, "DisplayPort")) {
            const char *dp = strstr(desc, "DisplayPort");
            const char *d = dp ? dp : desc;
            int num = 0;
            while (*d && !isdigit((unsigned char)*d)) d++;
            if (*d) num = atoi(d);
            nice = num ? g_strdup_printf("HDMI / DisplayPort %d", num) : g_strdup("HDMI / DisplayPort");
        } else if (strstr(desc, "Mic") || strstr(desc, "Microphone")) nice = g_strdup("Laptop microphone");
    }
    if (!nice) nice = g_strdup(desc);
    const char *rem[] = {"Analog Stereo", "(Stereo)", "USB-C", "USB", "Mono", "Stereo", NULL};
    for (int i = 0; rem[i]; i++) {
        char *t = replace_all(nice, rem[i], " ");
        g_free(nice); nice = t;
    }
    /* collapse spaces */
    GString *c = g_string_new(NULL);
    gboolean sp = FALSE;
    for (const char *p = nice; *p; p++) {
        if (isspace((unsigned char)*p)) { if (!sp) { g_string_append_c(c, ' '); sp = TRUE; } }
        else { g_string_append_c(c, *p); sp = FALSE; }
    }
    g_free(nice);
    char *res = g_string_free(c, FALSE);
    g_strstrip(res);
    return res;
}

static AudioSnap *audio_gather(void) {
    AudioSnap *sn = g_new0(AudioSnap, 1);
    sn->sinks = g_ptr_array_new_with_free_func(audiodev_free);
    const char *c1[] = {"pactl","get-sink-volume","@DEFAULT_SINK@",NULL};
    const char *c2[] = {"pactl","get-sink-mute","@DEFAULT_SINK@",NULL};
    const char *c3[] = {"pactl","get-source-volume","@DEFAULT_SOURCE@",NULL};
    const char *c4[] = {"pactl","get-source-mute","@DEFAULT_SOURCE@",NULL};
    const char *c5[] = {"pactl","get-default-sink",NULL};
    const char *c6[] = {"pactl","-f","json","list","sinks",NULL};
    char *o1 = sh_run(c1, 1500), *o2 = sh_run(c2, 1500);
    char *o3 = sh_run(c3, 1500), *o4 = sh_run(c4, 1500);
    char *o5 = sh_run(c5, 1500), *o6 = sh_run(c6, 2000);
    sn->out_vol = parse_pct(o1);
    sn->out_muted = strstr(o2, "yes") != NULL;
    sn->in_vol = parse_pct(o3);
    sn->in_muted = strstr(o4, "yes") != NULL;
    g_strstrip(o5);
    sn->def_sink = o5;
    g_free(o1); g_free(o2); g_free(o3); g_free(o4);

    JsonParser *jp = json_parser_new();
    if (json_parser_load_from_data(jp, o6, -1, NULL)) {
        JsonNode *root = json_parser_get_root(jp);
        if (root && JSON_NODE_HOLDS_ARRAY(root)) {
            JsonArray *arr = json_node_get_array(root);
            for (guint i = 0; i < json_array_get_length(arr); i++) {
                JsonObject *d = json_array_get_object_element(arr, i);
                const char *nm = json_object_has_member(d, "name") ? json_object_get_string_member(d, "name") : "";
                const char *desc = json_object_has_member(d, "description") ? json_object_get_string_member(d, "description") : "";
                if (g_str_has_suffix(nm, ".monitor") || g_str_has_prefix(nm, "effect_")) continue;
                if (json_object_has_member(d, "properties")) {
                    JsonObject *pr = json_object_get_object_member(d, "properties");
                    if (pr && json_object_has_member(pr, "node.virtual") &&
                        strcmp(json_object_get_string_member(pr, "node.virtual"), "true") == 0) continue;
                }
                if (json_object_has_member(d, "ports")) {
                    JsonArray *ports = json_object_get_array_member(d, "ports");
                    guint pn = json_array_get_length(ports);
                    if (pn > 0 && strcmp(nm, sn->def_sink) != 0) {
                        gboolean any_avail = FALSE;
                        for (guint j = 0; j < pn; j++) {
                            JsonObject *po = json_array_get_object_element(ports, j);
                            const char *av = json_object_has_member(po, "availability") ? json_object_get_string_member(po, "availability") : "";
                            if (strcmp(av, "not available") != 0) { any_avail = TRUE; break; }
                        }
                        if (!any_avail) continue;
                    }
                }
                AudioDev *ad = g_new(AudioDev, 1);
                ad->name = g_strdup(nm);
                ad->nice = friendly_audio_name(desc);
                g_ptr_array_add(sn->sinks, ad);
            }
        }
    }
    g_object_unref(jp);
    g_free(o6);
    return sn;
}

static void audio_refresh(void);
static gboolean audio_refresh_once(gpointer d) { audio_refresh(); return G_SOURCE_REMOVE; }

static void on_use_sink(GtkButton *b, gpointer data) {
    const char *name = data;
    const char *argv[] = {"pactl","set-default-sink",name,NULL};
    spawn_detached(argv);
    g_timeout_add(120, audio_refresh_once, NULL);
}

static gboolean audio_apply_ui(gpointer data) {
    AudioSnap *sn = data;
    AudioPanel *a = G_AUD;
    char buf[16];
    a->lock_out = TRUE;
    gtk_range_set_value(GTK_RANGE(a->out_scale), sn->out_vol);
    snprintf(buf, sizeof(buf), "%d%%", sn->out_vol);
    gtk_label_set_text(GTK_LABEL(a->out_val), buf);
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(a->out_mute), sn->out_muted);
    a->lock_out = FALSE;

    a->lock_in = TRUE;
    gtk_range_set_value(GTK_RANGE(a->in_scale), sn->in_vol);
    snprintf(buf, sizeof(buf), "%d%%", sn->in_vol);
    gtk_label_set_text(GTK_LABEL(a->in_val), buf);
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(a->in_mute), sn->in_muted);
    a->lock_in = FALSE;

    clear_box(a->sinks_box);
    for (guint i = 0; i < sn->sinks->len; i++) {
        AudioDev *ad = g_ptr_array_index(sn->sinks, i);
        GtkWidget *row = mk_box(GTK_ORIENTATION_HORIZONTAL, 10);
        gtk_widget_add_css_class(row, "row");
        gboolean is_def = strcmp(ad->name, sn->def_sink) == 0;
        if (is_def) gtk_widget_add_css_class(row, "active");
        char *dl = g_ascii_strdown(ad->name, -1);
        gunichar ic = strstr(ad->name, "bluez") ? 0xF02CB : (strstr(dl, "usb") ? 0xF02CE : 0xF04C3);
        g_free(dl);
        char *ics = unichar_str(ic);
        gtk_box_append(GTK_BOX(row), lbl(ics, "icon", NULL, 0)); g_free(ics);
        GtkWidget *nl = lbl(ad->nice, NULL, NULL, 0);
        gtk_widget_set_hexpand(nl, TRUE);
        gtk_label_set_ellipsize(GTK_LABEL(nl), PANGO_ELLIPSIZE_END);
        gtk_label_set_max_width_chars(GTK_LABEL(nl), 28);
        gtk_box_append(GTK_BOX(row), nl);
        if (!is_def) {
            char *nc = g_strdup(ad->name);
            GtkWidget *ub = mk_btn("Use", "pillbtn", NULL, G_CALLBACK(on_use_sink), nc);
            g_object_set_data_full(G_OBJECT(ub), "sink-name", nc, g_free);
            gtk_box_append(GTK_BOX(row), ub);
        }
        gtk_box_append(GTK_BOX(a->sinks_box), row);
    }
    g_free(sn->def_sink);
    g_ptr_array_free(sn->sinks, TRUE);
    g_free(sn);
    return G_SOURCE_REMOVE;
}

static gpointer audio_gather_bg(gpointer d) {
    g_idle_add(audio_apply_ui, audio_gather());
    return NULL;
}

static void audio_refresh(void) { bg_spawn(audio_gather_bg, NULL); }

static void on_out_vol(GtkRange *r, gpointer d) {
    if (G_AUD->lock_out) return;
    int v = (int)gtk_range_get_value(r);
    char b[16]; snprintf(b, sizeof(b), "%d%%", v);
    gtk_label_set_text(GTK_LABEL(G_AUD->out_val), b);
    const char *argv[] = {"pactl","set-sink-volume","@DEFAULT_SINK@",b,NULL};
    spawn_detached(argv);
}
static void on_in_vol(GtkRange *r, gpointer d) {
    if (G_AUD->lock_in) return;
    int v = (int)gtk_range_get_value(r);
    char b[16]; snprintf(b, sizeof(b), "%d%%", v);
    gtk_label_set_text(GTK_LABEL(G_AUD->in_val), b);
    const char *argv[] = {"pactl","set-source-volume","@DEFAULT_SOURCE@",b,NULL};
    spawn_detached(argv);
}
static void on_out_mute(GtkToggleButton *b, gpointer d) {
    if (G_AUD->lock_out) return;
    const char *argv[] = {"pactl","set-sink-mute","@DEFAULT_SINK@",gtk_toggle_button_get_active(b)?"1":"0",NULL};
    spawn_detached(argv);
}
static void on_in_mute(GtkToggleButton *b, gpointer d) {
    if (G_AUD->lock_in) return;
    const char *argv[] = {"pactl","set-source-mute","@DEFAULT_SOURCE@",gtk_toggle_button_get_active(b)?"1":"0",NULL};
    spawn_detached(argv);
}
static void on_mixer(GtkButton *b, gpointer d) {
    const char *argv[] = {"uwsm","app","--","pavucontrol",NULL};
    spawn_detached(argv);
    panel_quit();
}

static GtkWidget *build_audio(int *out_width, gboolean *out_center) {
    *out_width = 400; *out_center = FALSE;
    AudioPanel *a = g_new0(AudioPanel, 1);
    G_AUD = a;
    GtkWidget *root = mk_box(GTK_ORIENTATION_VERTICAL, 10);
    GtkWidget *head = mk_box(GTK_ORIENTATION_HORIZONTAL, 8);
    char *ic = unichar_str(0xF057E);
    gtk_box_append(GTK_BOX(head), lbl(ic, "icon", NULL, 0));
    gtk_box_append(GTK_BOX(head), lbl("Sound", "title", NULL, 0));
    gtk_box_append(GTK_BOX(root), head);

    int maxv = max_volume_setting();
    for (int src = 0; src < 2; src++) {
        GtkWidget *row = mk_box(GTK_ORIENTATION_HORIZONTAL, 10);
        char *mic = src ? unichar_str(0xF036D) : g_strdup(ic);
        GtkWidget *mt = gtk_toggle_button_new_with_label(mic); g_free(mic);
        gtk_widget_add_css_class(mt, "flat-btn");
        gtk_box_append(GTK_BOX(row), mt);
        GtkWidget *col = mk_box(GTK_ORIENTATION_VERTICAL, 2);
        gtk_widget_set_hexpand(col, TRUE);
        gtk_box_append(GTK_BOX(col), lbl(src ? "Microphone" : "Output", "stat", NULL, 0));
        GtkWidget *sc = gtk_scale_new_with_range(GTK_ORIENTATION_HORIZONTAL, 0, src ? 100 : maxv, 1);
        gtk_scale_set_draw_value(GTK_SCALE(sc), FALSE);
        if (!src && maxv > 100) gtk_scale_add_mark(GTK_SCALE(sc), 100, GTK_POS_BOTTOM, NULL);
        gtk_box_append(GTK_BOX(col), sc);
        gtk_box_append(GTK_BOX(row), col);
        GtkWidget *vl = lbl("", "statval", NULL, 1);
        gtk_label_set_width_chars(GTK_LABEL(vl), 5);
        gtk_box_append(GTK_BOX(row), vl);
        gtk_box_append(GTK_BOX(root), row);
        if (!src) {
            a->out_scale = sc; a->out_val = vl; a->out_mute = mt;
            g_signal_connect(sc, "value-changed", G_CALLBACK(on_out_vol), NULL);
            g_signal_connect(mt, "toggled", G_CALLBACK(on_out_mute), NULL);
            a->sinks_box = mk_box(GTK_ORIENTATION_VERTICAL, 4);
            gtk_box_append(GTK_BOX(root), a->sinks_box);
            GtkWidget *sep = gtk_separator_new(GTK_ORIENTATION_HORIZONTAL);
            gtk_widget_add_css_class(sep, "sep");
            gtk_box_append(GTK_BOX(root), sep);
        } else {
            a->in_scale = sc; a->in_val = vl; a->in_mute = mt;
            g_signal_connect(sc, "value-changed", G_CALLBACK(on_in_vol), NULL);
            g_signal_connect(mt, "toggled", G_CALLBACK(on_in_mute), NULL);
        }
    }
    g_free(ic);
    GtkWidget *foot = mk_box(GTK_ORIENTATION_HORIZONTAL, 8);
    gtk_box_append(GTK_BOX(foot), lbl("", NULL, NULL, 0));
    gtk_widget_set_hexpand(gtk_widget_get_first_child(foot), TRUE);
    gtk_box_append(GTK_BOX(foot), mk_btn("Mixer…", "flat-btn", NULL, G_CALLBACK(on_mixer), NULL));
    gtk_box_append(GTK_BOX(root), foot);
    audio_refresh();
    return root;
}

/* ============================================================================
 * 4. MEDIA PANEL (async playerctl, cached square-cropped art)
 * ========================================================================== */
typedef struct {
    GtkWidget *root, *head, *body;
    GtkWidget *art, *t_title, *t_artist, *t_album, *seek, *t_pos, *t_len;
    GtkWidget *b_shuffle, *b_prev, *b_play, *b_next, *b_loop, *vol, *vol_lbl;
    GtkWidget *pick;
    GPtrArray *players;
    char *player;
    char *art_url;
    char *art_dir;
    gboolean seeking, vol_lock, body_built;
} MediaPanel;

static MediaPanel *G_MED = NULL;

static char *fmt_sec(double s) {
    if (s < 0) s = 0;
    int t = (int)s;
    return g_strdup_printf("%d:%02d", t / 60, t % 60);
}

static char *pc_run(const char *player, const char *a1, const char *a2, const char *a3) {
    const char *argv[8];
    int i = 0;
    argv[i++] = "playerctl";
    if (player && *player) { argv[i++] = "-p"; argv[i++] = player; }
    if (a1) argv[i++] = a1;
    if (a2) argv[i++] = a2;
    if (a3) argv[i++] = a3;
    argv[i] = NULL;
    char *o = sh_run(argv, 2000);
    g_strstrip(o);
    return o;
}

static gboolean media_set_art_ui(gpointer data) {
    char *path = data;
    if (path && G_MED->art) {
        GdkPixbuf *pb = gdk_pixbuf_new_from_file(path, NULL);
        if (pb) {
            int w = gdk_pixbuf_get_width(pb), h = gdk_pixbuf_get_height(pb);
            int side = w < h ? w : h;
            GdkPixbuf *sub = gdk_pixbuf_new_subpixbuf(pb, (w - side) / 2, (h - side) / 2, side, side);
            GdkPixbuf *sc = gdk_pixbuf_scale_simple(sub, 150, 150, GDK_INTERP_BILINEAR);
            if (sc) {
                GdkTexture *tex = gdk_texture_new_for_pixbuf(sc);
                gtk_picture_set_paintable(GTK_PICTURE(G_MED->art), GDK_PAINTABLE(tex));
                g_object_unref(tex); g_object_unref(sc);
            }
            g_object_unref(sub); g_object_unref(pb);
        }
    }
    g_free(path);
    return G_SOURCE_REMOVE;
}

static gpointer media_fetch_art_bg(gpointer data) {
    char *url = data;
    char *path = NULL;
    if (g_str_has_prefix(url, "file://")) {
        path = g_strdup(url + 7);
    } else if (g_str_has_prefix(url, "http")) {
        char *md5 = g_compute_checksum_for_string(G_CHECKSUM_MD5, url, -1);
        path = g_strdup_printf("%s/%s.jpg", G_MED->art_dir, md5);
        g_free(md5);
        if (!g_file_test(path, G_FILE_TEST_EXISTS)) {
            const char *argv[] = {"curl","-fsSL","--max-time","6","-A","desktop-panel","-o",path,url,NULL};
            g_free(sh_run(argv, 7000));
        }
        if (!g_file_test(path, G_FILE_TEST_EXISTS)) { g_free(path); path = NULL; }
    }
    g_free(url);
    if (path) g_idle_add(media_set_art_ui, path);
    return NULL;
}

typedef struct {
    char *meta, *shuffle, *loop;
} MediaSnap;

static gboolean media_apply_ui(gpointer data) {
    MediaSnap *sn = data;
    MediaPanel *m = G_MED;
    if (!m->body_built) { g_free(sn->meta); g_free(sn->shuffle); g_free(sn->loop); g_free(sn); return G_SOURCE_REMOVE; }
    char **parts = g_strsplit(sn->meta, "\t", -1);
    int n = (int)g_strv_length(parts);
    const char *status = n > 0 ? parts[0] : "";
    const char *title  = n > 1 ? parts[1] : "";
    const char *artist = n > 2 ? parts[2] : "";
    const char *album  = n > 3 ? parts[3] : "";
    const char *art    = n > 4 ? parts[4] : "";
    const char *len_s  = n > 5 ? parts[5] : "0";
    const char *pos_s  = n > 6 ? parts[6] : "0";
    const char *vol_s  = n > 7 ? parts[7] : "";

    gtk_label_set_text(GTK_LABEL(m->t_title), *title ? title : "Unknown title");
    gtk_label_set_text(GTK_LABEL(m->t_artist), artist);
    gtk_label_set_text(GTK_LABEL(m->t_album), album);
    char *pi = unichar_str(strcmp(status, "Playing") == 0 ? 0xF03E4 : 0xF040A);
    gtk_button_set_label(GTK_BUTTON(m->b_play), pi); g_free(pi);

    double ln = atof(len_s) / 1e6, ps = atof(pos_s) / 1e6;
    if (ln > 0 && !m->seeking) {
        gtk_range_set_range(GTK_RANGE(m->seek), 0, ln);
        gtk_range_set_value(GTK_RANGE(m->seek), ps);
    }
    char *fs = fmt_sec(ps), *fl = fmt_sec(ln);
    gtk_label_set_text(GTK_LABEL(m->t_pos), fs); g_free(fs);
    gtk_label_set_text(GTK_LABEL(m->t_len), fl); g_free(fl);

    if (strcmp(sn->shuffle, "On") == 0) gtk_widget_add_css_class(m->b_shuffle, "on");
    else gtk_widget_remove_css_class(m->b_shuffle, "on");
    gboolean loop_on = strcmp(sn->loop, "Playlist") == 0 || strcmp(sn->loop, "Track") == 0;
    if (loop_on) gtk_widget_add_css_class(m->b_loop, "on");
    else gtk_widget_remove_css_class(m->b_loop, "on");
    char *li = unichar_str(strcmp(sn->loop, "Track") == 0 ? 0xF0458 : 0xF0456);
    gtk_button_set_label(GTK_BUTTON(m->b_loop), li); g_free(li);

    if (*vol_s) {
        double v = atof(vol_s);
        m->vol_lock = TRUE;
        gtk_range_set_value(GTK_RANGE(m->vol), v * 100.0);
        char vb[16]; snprintf(vb, sizeof(vb), "%d%%", (int)(v * 100.0));
        gtk_label_set_text(GTK_LABEL(m->vol_lbl), vb);
        m->vol_lock = FALSE;
    }
    if (*art && (!m->art_url || strcmp(m->art_url, art) != 0)) {
        g_free(m->art_url); m->art_url = g_strdup(art);
        bg_spawn(media_fetch_art_bg, g_strdup(art));
    }
    g_strfreev(parts);
    g_free(sn->meta); g_free(sn->shuffle); g_free(sn->loop); g_free(sn);
    return G_SOURCE_REMOVE;
}

static gpointer media_gather_bg(gpointer data) {
    char *p = data;
    MediaSnap *sn = g_new0(MediaSnap, 1);
    sn->meta = pc_run(p, "metadata", "--format",
        "{{status}}\t{{title}}\t{{artist}}\t{{album}}\t{{mpris:artUrl}}\t{{mpris:length}}\t{{position}}\t{{volume}}");
    sn->shuffle = pc_run(p, "shuffle", NULL, NULL);
    sn->loop = pc_run(p, "loop", NULL, NULL);
    g_free(p);
    g_idle_add(media_apply_ui, sn);
    return NULL;
}

static void media_refresh(void) {
    if (G_MED && G_MED->player) bg_spawn(media_gather_bg, g_strdup(G_MED->player));
}
static gboolean media_tick(gpointer d) { media_refresh(); return G_SOURCE_CONTINUE; }
static gboolean media_refresh_once(gpointer d) { media_refresh(); return G_SOURCE_REMOVE; }

static void on_med_cmd(GtkButton *b, gpointer data) {
    if (!G_MED->player) return;
    g_free(pc_run(G_MED->player, (const char *)data, NULL, NULL));
    g_timeout_add(250, media_refresh_once, NULL);
}
static void on_med_shuffle(GtkButton *b, gpointer d) {
    if (!G_MED->player) return;
    g_free(pc_run(G_MED->player, "shuffle", "toggle", NULL));
    g_timeout_add(250, media_refresh_once, NULL);
}
static void on_med_loop(GtkButton *b, gpointer d) {
    if (!G_MED->player) return;
    char *cur = pc_run(G_MED->player, "loop", NULL, NULL);
    const char *nxt = strcmp(cur, "None") == 0 ? "Playlist" : (strcmp(cur, "Playlist") == 0 ? "Track" : "None");
    g_free(cur);
    g_free(pc_run(G_MED->player, "loop", nxt, NULL));
    g_timeout_add(250, media_refresh_once, NULL);
}
static void on_med_seek_press(GtkGestureClick *g, int n, double x, double y, gpointer d) { G_MED->seeking = TRUE; }
static void on_med_seek_rel(GtkGestureClick *g, int n, double x, double y, gpointer d) {
    if (!G_MED->player) return;
    char b[32]; snprintf(b, sizeof(b), "%d", (int)gtk_range_get_value(GTK_RANGE(G_MED->seek)));
    const char *argv[] = {"playerctl","-p",G_MED->player,"position",b,NULL};
    spawn_detached(argv);
    G_MED->seeking = FALSE;
}
static void on_med_vol(GtkRange *r, gpointer d) {
    if (G_MED->vol_lock || !G_MED->player) return;
    double v = gtk_range_get_value(r);
    char b[16], lb[16];
    snprintf(b, sizeof(b), "%.2f", v / 100.0);
    snprintf(lb, sizeof(lb), "%d%%", (int)v);
    gtk_label_set_text(GTK_LABEL(G_MED->vol_lbl), lb);
    const char *argv[] = {"playerctl","-p",G_MED->player,"volume",b,NULL};
    spawn_detached(argv);
}
static void on_med_sound(GtkButton *b, gpointer d) {
    char *sa = g_build_filename(G_HOME, ".local/bin/settings-app", NULL);
    const char *argv[] = {sa, "sound", NULL};
    spawn_detached(argv); g_free(sa);
    panel_quit();
}
static void on_med_focus(GtkButton *b, gpointer d) {
    if (!G_MED->player) return;
    char *dot = strchr(G_MED->player, '.');
    char *nm = dot ? g_strndup(G_MED->player, (gsize)(dot - G_MED->player)) : g_strdup(G_MED->player);
    char *nl = g_ascii_strdown(nm, -1); g_free(nm);
    char *expr = g_strdup_printf("hl.dsp.focus({ window = \"class:(?i)%s\" })", nl);
    const char *argv[] = {"hyprctl","dispatch",expr,NULL};
    spawn_detached(argv);
    g_free(expr); g_free(nl);
    panel_quit();
}
static void on_med_spotify(GtkButton *b, gpointer d) {
    const char *argv[] = {"uwsm","app","--","spotify-launcher",NULL};
    spawn_detached(argv);
    panel_quit();
}
static void on_med_pick(GObject *obj, GParamSpec *ps, gpointer d) {
    guint idx = gtk_drop_down_get_selected(GTK_DROP_DOWN(obj));
    if (idx < G_MED->players->len) {
        g_free(G_MED->player);
        G_MED->player = g_strdup(g_ptr_array_index(G_MED->players, idx));
        g_free(G_MED->art_url); G_MED->art_url = NULL;
        media_refresh();
    }
}

static gboolean media_init_ui(gpointer data) {
    GPtrArray *players = data;
    MediaPanel *m = G_MED;
    clear_box(m->body);
    if (!players || players->len == 0) {
        if (players) g_ptr_array_free(players, TRUE);
        gtk_box_append(GTK_BOX(m->body), lbl("Nothing is playing.\nPlay music or a video in any app.", "dim", NULL, 0));
        char *sp = g_find_program_in_path("spotify-launcher");
        if (sp) {
            GtkWidget *sb = mk_btn("Open Spotify", "pillbtn", NULL, G_CALLBACK(on_med_spotify), NULL);
            gtk_widget_set_halign(sb, GTK_ALIGN_START);
            gtk_box_append(GTK_BOX(m->body), sb);
            g_free(sp);
        }
        return G_SOURCE_REMOVE;
    }
    m->players = players;
    /* players[0] is pre-selected active/playing player */
    if (m->players->len > 1) {
        const char **strs = g_new0(const char *, m->players->len + 1);
        GPtrArray *tmp = g_ptr_array_new_with_free_func(g_free);
        guint sel = 0;
        for (guint i = 0; i < m->players->len; i++) {
            char *p = g_ptr_array_index(m->players, i);
            char *dot = strchr(p, '.');
            char *nm = dot ? g_strndup(p, (gsize)(dot - p)) : g_strdup(p);
            if (nm[0]) nm[0] = (char)toupper((unsigned char)nm[0]);
            g_ptr_array_add(tmp, nm);
            strs[i] = nm;
            if (m->player && strcmp(p, m->player) == 0) sel = i;
        }
        m->pick = gtk_drop_down_new_from_strings(strs);
        gtk_drop_down_set_selected(GTK_DROP_DOWN(m->pick), sel);
        g_signal_connect(m->pick, "notify::selected", G_CALLBACK(on_med_pick), NULL);
        gtk_box_append(GTK_BOX(m->head), m->pick);
        g_free(strs);
        g_ptr_array_free(tmp, TRUE);
    }

    GtkWidget *top = mk_box(GTK_ORIENTATION_HORIZONTAL, 14);
    m->art = gtk_picture_new();
    gtk_picture_set_content_fit(GTK_PICTURE(m->art), GTK_CONTENT_FIT_COVER);
    gtk_picture_set_can_shrink(GTK_PICTURE(m->art), TRUE);
    gtk_widget_set_valign(m->art, GTK_ALIGN_CENTER);
    gtk_widget_set_overflow(m->art, GTK_OVERFLOW_HIDDEN);
    gtk_widget_set_size_request(m->art, 120, 120);
    gtk_widget_add_css_class(m->art, "art");
    gtk_box_append(GTK_BOX(top), m->art);

    GtkWidget *info = mk_box(GTK_ORIENTATION_VERTICAL, 4);
    gtk_widget_set_valign(info, GTK_ALIGN_CENTER);
    gtk_widget_set_hexpand(info, TRUE);
    m->t_title = lbl("", "songtitle", NULL, 0);
    gtk_label_set_wrap(GTK_LABEL(m->t_title), TRUE);
    gtk_label_set_max_width_chars(GTK_LABEL(m->t_title), 22);
    gtk_label_set_lines(GTK_LABEL(m->t_title), 2);
    gtk_label_set_ellipsize(GTK_LABEL(m->t_title), PANGO_ELLIPSIZE_END);
    m->t_artist = lbl("", "accent", NULL, 0);
    gtk_label_set_ellipsize(GTK_LABEL(m->t_artist), PANGO_ELLIPSIZE_END);
    gtk_label_set_max_width_chars(GTK_LABEL(m->t_artist), 26);
    m->t_album = lbl("", "dim", NULL, 0);
    gtk_label_set_ellipsize(GTK_LABEL(m->t_album), PANGO_ELLIPSIZE_END);
    gtk_label_set_max_width_chars(GTK_LABEL(m->t_album), 26);
    gtk_box_append(GTK_BOX(info), m->t_title);
    gtk_box_append(GTK_BOX(info), m->t_artist);
    gtk_box_append(GTK_BOX(info), m->t_album);
    gtk_box_append(GTK_BOX(top), info);
    gtk_box_append(GTK_BOX(m->body), top);

    m->seek = gtk_scale_new_with_range(GTK_ORIENTATION_HORIZONTAL, 0, 1, 1);
    gtk_scale_set_draw_value(GTK_SCALE(m->seek), FALSE);
    GtkGesture *drag = gtk_gesture_click_new();
    g_signal_connect(drag, "pressed", G_CALLBACK(on_med_seek_press), NULL);
    g_signal_connect(drag, "released", G_CALLBACK(on_med_seek_rel), NULL);
    gtk_widget_add_controller(m->seek, GTK_EVENT_CONTROLLER(drag));
    gtk_box_append(GTK_BOX(m->body), m->seek);

    GtkWidget *times = mk_box(GTK_ORIENTATION_HORIZONTAL, 8);
    m->t_pos = lbl("0:00", "dim", NULL, 0); gtk_widget_set_hexpand(m->t_pos, TRUE);
    m->t_len = lbl("0:00", "dim", NULL, 1);
    gtk_box_append(GTK_BOX(times), m->t_pos);
    gtk_box_append(GTK_BOX(times), m->t_len);
    gtk_box_append(GTK_BOX(m->body), times);

    GtkWidget *ctl = mk_box(GTK_ORIENTATION_HORIZONTAL, 6);
    gtk_widget_set_halign(ctl, GTK_ALIGN_CENTER);
    char *i1=unichar_str(0xF049D),*i2=unichar_str(0xF04AE),*i3=unichar_str(0xF040A),*i4=unichar_str(0xF04AD),*i5=unichar_str(0xF0456);
    m->b_shuffle = mk_btn(i1, "flat-btn", "mediabtn", G_CALLBACK(on_med_shuffle), NULL);
    m->b_prev    = mk_btn(i2, "flat-btn", "mediabtn", G_CALLBACK(on_med_cmd), "previous");
    m->b_play    = mk_btn(i3, "playbtn", NULL, G_CALLBACK(on_med_cmd), "play-pause");
    m->b_next    = mk_btn(i4, "flat-btn", "mediabtn", G_CALLBACK(on_med_cmd), "next");
    m->b_loop    = mk_btn(i5, "flat-btn", "mediabtn", G_CALLBACK(on_med_loop), NULL);
    g_free(i1);g_free(i2);g_free(i3);g_free(i4);g_free(i5);
    gtk_box_append(GTK_BOX(ctl), m->b_shuffle);
    gtk_box_append(GTK_BOX(ctl), m->b_prev);
    gtk_box_append(GTK_BOX(ctl), m->b_play);
    gtk_box_append(GTK_BOX(ctl), m->b_next);
    gtk_box_append(GTK_BOX(ctl), m->b_loop);
    gtk_box_append(GTK_BOX(m->body), ctl);

    GtkWidget *vol = mk_box(GTK_ORIENTATION_HORIZONTAL, 10);
    char *vi = unichar_str(0xF057E);
    gtk_box_append(GTK_BOX(vol), lbl(vi, "icon", NULL, 0)); g_free(vi);
    m->vol = gtk_scale_new_with_range(GTK_ORIENTATION_HORIZONTAL, 0, 100, 1);
    gtk_widget_set_hexpand(m->vol, TRUE);
    gtk_scale_set_draw_value(GTK_SCALE(m->vol), FALSE);
    g_signal_connect(m->vol, "value-changed", G_CALLBACK(on_med_vol), NULL);
    gtk_box_append(GTK_BOX(vol), m->vol);
    m->vol_lbl = lbl("", "statval", NULL, 1);
    gtk_label_set_width_chars(GTK_LABEL(m->vol_lbl), 4);
    gtk_box_append(GTK_BOX(vol), m->vol_lbl);
    gtk_box_append(GTK_BOX(m->body), vol);

    GtkWidget *foot = mk_box(GTK_ORIENTATION_HORIZONTAL, 8);
    GtkWidget *fl = lbl("Player volume · sound settings for EQ", "muted", NULL, 0);
    gtk_widget_set_hexpand(fl, TRUE);
    gtk_box_append(GTK_BOX(foot), fl);
    gtk_box_append(GTK_BOX(foot), mk_btn("Sound…", "flat-btn", NULL, G_CALLBACK(on_med_sound), NULL));
    gtk_box_append(GTK_BOX(foot), mk_btn("Open player", "pillbtn", NULL, G_CALLBACK(on_med_focus), NULL));
    gtk_box_append(GTK_BOX(m->body), foot);

    m->body_built = TRUE;
    media_refresh();
    g_timeout_add(1000, media_tick, NULL);
    return G_SOURCE_REMOVE;
}

static gpointer media_discover_bg(gpointer d) {
    char *out = pc_run(NULL, "-l", NULL, NULL);
    GPtrArray *players = g_ptr_array_new_with_free_func(g_free);
    char **lines = g_strsplit(out, "\n", -1);
    g_free(out);
    char *pref = NULL;
    for (int i = 0; lines[i]; i++) {
        g_strstrip(lines[i]);
        if (!*lines[i]) continue;
        g_ptr_array_add(players, g_strdup(lines[i]));
        if (!pref) {
            char *st = pc_run(lines[i], "status", NULL, NULL);
            if (strcmp(st, "Playing") == 0) pref = g_strdup(lines[i]);
            g_free(st);
        }
    }
    g_strfreev(lines);
    if (players->len > 0) G_MED->player = pref ? pref : g_strdup(g_ptr_array_index(players, 0));
    else g_free(pref);
    g_idle_add(media_init_ui, players);
    return NULL;
}

static GtkWidget *build_media(int *out_width, gboolean *out_center) {
    *out_width = 400; *out_center = TRUE;
    MediaPanel *m = g_new0(MediaPanel, 1);
    G_MED = m;
    m->art_dir = g_build_filename(G_CACHE_DIR, "art", NULL);
    g_mkdir_with_parents(m->art_dir, 0755);

    m->root = mk_box(GTK_ORIENTATION_VERTICAL, 12);
    m->head = mk_box(GTK_ORIENTATION_HORIZONTAL, 10);
    char *ic = unichar_str(0xF075A);
    gtk_box_append(GTK_BOX(m->head), lbl(ic, "icon", NULL, 0)); g_free(ic);
    GtkWidget *tl = lbl("Now playing", "title", NULL, 0);
    gtk_widget_set_hexpand(tl, TRUE);
    gtk_box_append(GTK_BOX(m->head), tl);
    gtk_box_append(GTK_BOX(m->root), m->head);
    m->body = mk_box(GTK_ORIENTATION_VERTICAL, 12);
    gtk_box_append(GTK_BOX(m->root), m->body);
    bg_spawn(media_discover_bg, NULL);
    return m->root;
}

/* ============================================================================
 * 5. NETWORK PANEL (instant cache + async nmcli + password survives rescans)
 * ========================================================================== */
typedef struct {
    gboolean active, secure, known;
    char *ssid;
    int signal;
} WifiNet;

typedef struct {
    GtkWidget *sw, *status, *list;
    char *expanded;
    char *pw_text;
    gboolean last_on;
    GPtrArray *last_nets;
    gboolean has_last;
} NetPanel;

static NetPanel *G_NET = NULL;
static void wifinet_free(gpointer p) { WifiNet *n = p; if (n) { g_free(n->ssid); g_free(n); } }

static void net_show(NetPanel *np, gboolean on, GPtrArray *nets);
static void net_refresh(gboolean rescan, gboolean fast);

static gboolean net_refresh_once(gpointer d) { net_refresh(FALSE, FALSE); return G_SOURCE_REMOVE; }

static GtkWidget *mk_switch(GCallback toggled_cb, gpointer data) {
    GtkWidget *tb = gtk_toggle_button_new();
    gtk_widget_add_css_class(tb, "psw");
    gtk_widget_set_valign(tb, GTK_ALIGN_CENTER);
    GtkWidget *knob = mk_box(GTK_ORIENTATION_HORIZONTAL, 0);
    gtk_widget_add_css_class(knob, "knob");
    gtk_widget_set_halign(knob, GTK_ALIGN_START);
    gtk_widget_set_valign(knob, GTK_ALIGN_CENTER);
    gtk_button_set_child(GTK_BUTTON(tb), knob);
    g_object_set_data(G_OBJECT(tb), "knob", knob);
    if (toggled_cb) g_signal_connect(tb, "toggled", toggled_cb, data);
    return tb;
}

static void psw_set_active(GtkWidget *tb, gboolean on, GCallback cb) {
    GtkWidget *knob = g_object_get_data(G_OBJECT(tb), "knob");
    if (knob) gtk_widget_set_halign(knob, on ? GTK_ALIGN_END : GTK_ALIGN_START);
    g_signal_handlers_block_by_func(tb, cb, NULL);
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(tb), on);
    g_signal_handlers_unblock_by_func(tb, cb, NULL);
}

static gboolean on_net_power(GtkToggleButton *tb, gpointer d) {
    gboolean state = gtk_toggle_button_get_active(tb);
    GtkWidget *knob = g_object_get_data(G_OBJECT(tb), "knob");
    if (knob) gtk_widget_set_halign(knob, state ? GTK_ALIGN_END : GTK_ALIGN_START);
    const char *argv[] = {"nmcli","radio","wifi",state?"on":"off",NULL};
    spawn_detached(argv);
    g_timeout_add(1500, net_refresh_once, NULL);
    return FALSE;
}

static void net_run_cmd(char **argv) {
    gtk_label_set_text(GTK_LABEL(G_NET->status), "Working…");
    g_free(G_NET->expanded); G_NET->expanded = NULL;
    g_free(G_NET->pw_text); G_NET->pw_text = g_strdup("");
    g_spawn_async(NULL, argv, NULL,
                  G_SPAWN_SEARCH_PATH | G_SPAWN_STDOUT_TO_DEV_NULL | G_SPAWN_STDERR_TO_DEV_NULL,
                  NULL, NULL, NULL, NULL);
    g_timeout_add(1200, net_refresh_once, NULL);
}

static void on_net_down(GtkButton *b, gpointer data) {
    char *argv[] = {"nmcli","connection","down","id",(char *)data,NULL};
    net_run_cmd(argv);
}
static void on_net_up(GtkButton *b, gpointer data) {
    char *argv[] = {"nmcli","connection","up","id",(char *)data,NULL};
    net_run_cmd(argv);
}
static void on_net_open(GtkButton *b, gpointer data) {
    char *argv[] = {"nmcli","device","wifi","connect",(char *)data,NULL};
    net_run_cmd(argv);
}
static void on_net_ask(GtkButton *b, gpointer data) {
    g_free(G_NET->expanded); G_NET->expanded = g_strdup((const char *)data);
    g_free(G_NET->pw_text); G_NET->pw_text = g_strdup("");
    if (G_NET->has_last) net_show(G_NET, G_NET->last_on, G_NET->last_nets);
}
static void on_pw_changed(GtkEditable *e, gpointer d) {
    g_free(G_NET->pw_text);
    G_NET->pw_text = g_strdup(gtk_editable_get_text(e));
}
static void on_pw_join(GtkWidget *w, gpointer data) {
    GtkEditable *e = data;
    const char *pw = gtk_editable_get_text(e);
    const char *ssid = g_object_get_data(G_OBJECT(e), "ssid");
    char *argv[] = {"nmcli","device","wifi","connect",(char *)ssid,"password",(char *)pw,NULL};
    net_run_cmd(argv);
}
static gboolean focus_pw_once(gpointer data) {
    GtkWidget *pw = data;
    if (GTK_IS_WIDGET(pw)) {
        gtk_widget_grab_focus(pw);
        gtk_editable_set_position(GTK_EDITABLE(pw), -1);
    }
    return G_SOURCE_REMOVE;
}
static void on_net_rescan(GtkButton *b, gpointer d) {
    gtk_label_set_text(GTK_LABEL(G_NET->status), "Scanning…");
    net_refresh(TRUE, FALSE);
}
static void on_net_settings(GtkButton *b, gpointer d) {
    const char *argv[] = {"uwsm","app","--","nm-connection-editor",NULL};
    spawn_detached(argv); panel_quit();
}

static void net_show(NetPanel *np, gboolean on, GPtrArray *nets) {
    psw_set_active(np->sw, on, G_CALLBACK(on_net_power));
    clear_box(np->list);
    if (!on) { gtk_label_set_text(GTK_LABEL(np->status), "Wi-Fi is off"); return; }

    const char *act_ssid = NULL;
    for (guint i = 0; i < nets->len; i++) {
        WifiNet *n = g_ptr_array_index(nets, i);
        if (n->active) { act_ssid = n->ssid; break; }
    }
    char *st = act_ssid ? g_strdup_printf("Connected to %s", act_ssid) : g_strdup("Not connected");
    gtk_label_set_text(GTK_LABEL(np->status), st); g_free(st);

    static const gunichar bars[5] = {0xF092F, 0xF091F, 0xF0922, 0xF0925, 0xF0928};
    guint limit = nets->len < 14 ? nets->len : 14;
    for (guint i = 0; i < limit; i++) {
        WifiNet *n = g_ptr_array_index(nets, i);
        GtkWidget *outer = mk_box(GTK_ORIENTATION_VERTICAL, 6);
        gtk_widget_add_css_class(outer, "row");
        if (n->active) gtk_widget_add_css_class(outer, "active");
        GtkWidget *row = mk_box(GTK_ORIENTATION_HORIZONTAL, 10);
        int bi = n->signal / 20; if (bi > 4) bi = 4; if (bi < 0) bi = 0;
        char *ic = unichar_str(bars[bi]);
        gtk_box_append(GTK_BOX(row), lbl(ic, "icon", NULL, 0)); g_free(ic);
        GtkWidget *txt = mk_box(GTK_ORIENTATION_VERTICAL, 0);
        gtk_widget_set_hexpand(txt, TRUE);
        GtkWidget *sl = lbl(n->ssid, NULL, NULL, 0);
        gtk_label_set_ellipsize(GTK_LABEL(sl), PANGO_ELLIPSIZE_END);
        gtk_label_set_max_width_chars(GTK_LABEL(sl), 22);
        gtk_box_append(GTK_BOX(txt), sl);
        char *sub = g_strdup_printf("%s%s · %d%%",
            n->active ? "Connected · " : (n->known ? "Saved · " : ""),
            n->secure ? "Secured" : "Open", n->signal);
        gtk_box_append(GTK_BOX(txt), lbl(sub, "dim", NULL, 0)); g_free(sub);
        gtk_box_append(GTK_BOX(row), txt);

        char *sc = g_strdup(n->ssid);
        GtkWidget *ab;
        if (n->active) ab = mk_btn("Disconnect", "pillbtn", NULL, G_CALLBACK(on_net_down), sc);
        else if (n->known) ab = mk_btn("Connect", "pillbtn", NULL, G_CALLBACK(on_net_up), sc);
        else if (!n->secure) ab = mk_btn("Connect", "pillbtn", NULL, G_CALLBACK(on_net_open), sc);
        else ab = mk_btn("Connect", "pillbtn", NULL, G_CALLBACK(on_net_ask), sc);
        g_object_set_data_full(G_OBJECT(ab), "ssid-copy", sc, g_free);
        gtk_box_append(GTK_BOX(row), ab);
        gtk_box_append(GTK_BOX(outer), row);

        if (np->expanded && strcmp(np->expanded, n->ssid) == 0) {
            GtkWidget *pw = gtk_password_entry_new();
            gtk_password_entry_set_show_peek_icon(GTK_PASSWORD_ENTRY(pw), TRUE);
            gtk_widget_set_hexpand(pw, TRUE);
            g_object_set(pw, "placeholder-text", "Password", NULL);
            if (np->pw_text) gtk_editable_set_text(GTK_EDITABLE(pw), np->pw_text);
            g_object_set_data_full(G_OBJECT(pw), "ssid", g_strdup(n->ssid), g_free);
            g_signal_connect(pw, "changed", G_CALLBACK(on_pw_changed), NULL);
            g_signal_connect(pw, "activate", G_CALLBACK(on_pw_join), pw);
            GtkWidget *prow = mk_box(GTK_ORIENTATION_HORIZONTAL, 8);
            gtk_box_append(GTK_BOX(prow), pw);
            gtk_box_append(GTK_BOX(prow), mk_btn("Join", "pillbtn", NULL, G_CALLBACK(on_pw_join), pw));
            gtk_box_append(GTK_BOX(outer), prow);
            g_idle_add(focus_pw_once, pw);
        }
        gtk_box_append(GTK_BOX(np->list), outer);
    }
}

typedef struct { gboolean on, fast; GPtrArray *nets; } NetSnap;
static int cmp_net(const void *a, const void *b) {
    const WifiNet *na = *(const WifiNet *const *)a, *nb = *(const WifiNet *const *)b;
    if (na->active != nb->active) return nb->active - na->active;
    return nb->signal - na->signal;
}

static void net_save_cache(gboolean on, GPtrArray *nets) {
    JsonBuilder *b = json_builder_new();
    json_builder_begin_array(b);
    json_builder_add_boolean_value(b, on);
    json_builder_begin_array(b);
    for (guint i = 0; i < nets->len; i++) {
        WifiNet *n = g_ptr_array_index(nets, i);
        json_builder_begin_object(b);
        json_builder_set_member_name(b, "active"); json_builder_add_boolean_value(b, n->active);
        json_builder_set_member_name(b, "ssid");   json_builder_add_string_value(b, n->ssid);
        json_builder_set_member_name(b, "signal"); json_builder_add_int_value(b, n->signal);
        json_builder_set_member_name(b, "secure"); json_builder_add_boolean_value(b, n->secure);
        json_builder_set_member_name(b, "known");  json_builder_add_boolean_value(b, n->known);
        json_builder_end_object(b);
    }
    json_builder_end_array(b);
    json_builder_end_array(b);
    JsonGenerator *gen = json_generator_new();
    JsonNode *root = json_builder_get_root(b);
    json_generator_set_root(gen, root);
    char *cp = g_build_filename(G_CACHE_DIR, "panel-network.json", NULL);
    json_generator_to_file(gen, cp, NULL);
    g_free(cp); json_node_free(root); g_object_unref(gen); g_object_unref(b);
}

static gboolean net_apply_ui(gpointer data) {
    NetSnap *sn = data;
    if (G_NET->last_nets) g_ptr_array_free(G_NET->last_nets, TRUE);
    G_NET->last_nets = sn->nets;
    G_NET->last_on = sn->on;
    G_NET->has_last = TRUE;
    net_show(G_NET, sn->on, sn->nets);
    gboolean fast = sn->fast;
    g_free(sn);
    if (fast) net_refresh(FALSE, FALSE);
    return G_SOURCE_REMOVE;
}

typedef struct { gboolean rescan, fast; } NetReq;

static gpointer net_gather_bg(gpointer data) {
    NetReq *rq = data;
    const char *c1[] = {"nmcli","radio","wifi",NULL};
    const char *c2[] = {"nmcli","-t","-f","NAME","connection","show",NULL};
    const char *c3[] = {"nmcli","-t","-f","IN-USE,SSID,SIGNAL,SECURITY","device","wifi","list",
                        "--rescan", rq->rescan ? "yes" : (rq->fast ? "no" : "auto"), NULL};
    char *o1 = sh_run(c1, 5000); g_strstrip(o1);
    gboolean on = strcmp(o1, "enabled") == 0; g_free(o1);

    GHashTable *known = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, NULL);
    char *o2 = sh_run(c2, 5000);
    char **kl = g_strsplit(o2, "\n", -1); g_free(o2);
    for (int i = 0; kl[i]; i++) if (*kl[i]) g_hash_table_insert(known, g_strdup(kl[i]), GINT_TO_POINTER(1));
    g_strfreev(kl);

    GHashTable *seen = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, NULL);
    GPtrArray *nets = g_ptr_array_new_with_free_func(wifinet_free);
    char *o3 = sh_run(c3, 18000);
    char **lines = g_strsplit(o3, "\n", -1); g_free(o3);
    for (int i = 0; lines[i]; i++) {
        if (!*lines[i]) continue;
        /* split on unescaped ':' */
        GPtrArray *f = g_ptr_array_new_with_free_func(g_free);
        GString *cur = g_string_new(NULL);
        for (const char *p = lines[i]; *p; p++) {
            if (*p == '\\' && p[1] == ':') { g_string_append_c(cur, ':'); p++; }
            else if (*p == ':') { g_ptr_array_add(f, g_string_free(cur, FALSE)); cur = g_string_new(NULL); }
            else g_string_append_c(cur, *p);
        }
        g_ptr_array_add(f, g_string_free(cur, FALSE));
        if (f->len >= 4) {
            const char *ssid = g_ptr_array_index(f, 1);
            if (*ssid && !g_hash_table_contains(seen, ssid)) {
                g_hash_table_insert(seen, g_strdup(ssid), GINT_TO_POINTER(1));
                WifiNet *n = g_new0(WifiNet, 1);
                n->active = strcmp(g_ptr_array_index(f, 0), "*") == 0;
                n->ssid = g_strdup(ssid);
                n->signal = atoi(g_ptr_array_index(f, 2));
                const char *sec = g_ptr_array_index(f, 3);
                n->secure = *sec && strcmp(sec, "--") != 0;
                n->known = g_hash_table_contains(known, ssid);
                g_ptr_array_add(nets, n);
            }
        }
        g_ptr_array_free(f, TRUE);
    }
    g_strfreev(lines);
    g_hash_table_destroy(seen);
    g_hash_table_destroy(known);
    g_ptr_array_sort(nets, cmp_net);
    net_save_cache(on, nets);

    NetSnap *sn = g_new0(NetSnap, 1);
    sn->on = on; sn->fast = rq->fast; sn->nets = nets;
    g_free(rq);
    g_idle_add(net_apply_ui, sn);
    return NULL;
}

static void net_refresh(gboolean rescan, gboolean fast) {
    NetReq *rq = g_new(NetReq, 1);
    rq->rescan = rescan; rq->fast = fast;
    bg_spawn(net_gather_bg, rq);
}

static gboolean net_ask_hook(gpointer data) {
    const char *ssid = g_getenv("PANEL_WIFI_ASK");
    if (ssid && *ssid) {
        g_free(G_NET->expanded); G_NET->expanded = g_strdup(ssid);
        g_free(G_NET->pw_text); G_NET->pw_text = g_strdup("");
        if (G_NET->has_last) net_show(G_NET, G_NET->last_on, G_NET->last_nets);
    }
    return G_SOURCE_REMOVE;
}

static GtkWidget *build_network(int *out_width, gboolean *out_center) {
    *out_width = 380; *out_center = FALSE;
    NetPanel *np = g_new0(NetPanel, 1);
    G_NET = np;
    np->pw_text = g_strdup("");

    GtkWidget *root = mk_box(GTK_ORIENTATION_VERTICAL, 10);
    GtkWidget *head = mk_box(GTK_ORIENTATION_HORIZONTAL, 8);
    char *ic = unichar_str(0xF05A9);
    gtk_box_append(GTK_BOX(head), lbl(ic, "icon", NULL, 0)); g_free(ic);
    GtkWidget *tl = lbl("Wi-Fi", "title", NULL, 0); gtk_widget_set_hexpand(tl, TRUE);
    gtk_box_append(GTK_BOX(head), tl);
    np->sw = mk_switch(G_CALLBACK(on_net_power), NULL);
    gtk_box_append(GTK_BOX(head), np->sw);
    gtk_box_append(GTK_BOX(root), head);

    np->status = lbl("", "dim", NULL, 0);
    gtk_box_append(GTK_BOX(root), np->status);
    GtkWidget *sc = gtk_scrolled_window_new();
    gtk_scrolled_window_set_min_content_height(GTK_SCROLLED_WINDOW(sc), 120);
    gtk_scrolled_window_set_max_content_height(GTK_SCROLLED_WINDOW(sc), 400);
    gtk_scrolled_window_set_propagate_natural_height(GTK_SCROLLED_WINDOW(sc), TRUE);
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(sc), GTK_POLICY_NEVER, GTK_POLICY_AUTOMATIC);
    np->list = mk_box(GTK_ORIENTATION_VERTICAL, 6);
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(sc), np->list);
    gtk_box_append(GTK_BOX(root), sc);

    GtkWidget *foot = mk_box(GTK_ORIENTATION_HORIZONTAL, 8);
    gtk_box_append(GTK_BOX(foot), mk_btn("Rescan", "pillbtn", NULL, G_CALLBACK(on_net_rescan), NULL));
    GtkWidget *sp = mk_box(GTK_ORIENTATION_HORIZONTAL, 0); gtk_widget_set_hexpand(sp, TRUE);
    gtk_box_append(GTK_BOX(foot), sp);
    gtk_box_append(GTK_BOX(foot), mk_btn("Settings…", "flat-btn", NULL, G_CALLBACK(on_net_settings), NULL));
    gtk_box_append(GTK_BOX(root), foot);

    /* Load cache immediately */
    char *cp = g_build_filename(G_CACHE_DIR, "panel-network.json", NULL);
    JsonParser *jp = json_parser_new();
    if (json_parser_load_from_file(jp, cp, NULL)) {
        JsonNode *rn = json_parser_get_root(jp);
        if (rn && JSON_NODE_HOLDS_ARRAY(rn) && json_array_get_length(json_node_get_array(rn)) >= 2) {
            JsonArray *top = json_node_get_array(rn);
            gboolean on = json_array_get_boolean_element(top, 0);
            JsonArray *arr = json_array_get_array_element(top, 1);
            GPtrArray *nets = g_ptr_array_new_with_free_func(wifinet_free);
            for (guint i = 0; i < json_array_get_length(arr); i++) {
                JsonObject *o = json_array_get_object_element(arr, i);
                WifiNet *n = g_new0(WifiNet, 1);
                n->active = json_object_get_boolean_member(o, "active");
                n->ssid = g_strdup(json_object_get_string_member(o, "ssid"));
                n->signal = (int)json_object_get_int_member(o, "signal");
                n->secure = json_object_get_boolean_member(o, "secure");
                n->known = json_object_get_boolean_member(o, "known");
                g_ptr_array_add(nets, n);
            }
            np->last_on = on; np->last_nets = nets; np->has_last = TRUE;
            net_show(np, on, nets);
            char *u = g_strdup_printf("%s  ·  updating…", gtk_label_get_text(GTK_LABEL(np->status)));
            gtk_label_set_text(GTK_LABEL(np->status), u); g_free(u);
        }
    } else {
        gtk_label_set_text(GTK_LABEL(np->status), "Looking for networks…");
    }
    g_object_unref(jp); g_free(cp);

    net_refresh(FALSE, TRUE);
    if (g_getenv("PANEL_WIFI_ASK")) g_timeout_add(300, net_ask_hook, NULL);
    return root;
}

/* ============================================================================
 * 6. BLUETOOTH PANEL (instant cache + async BlueZ D-Bus ObjectManager + agent)
 * ========================================================================== */
static const char *BT_AGENT_PATH = "/org/enishi/bt_agent";
static const char *BT_AGENT_XML =
    "<node><interface name=\"org.bluez.Agent1\">"
    "<method name=\"Release\"/>"
    "<method name=\"RequestPinCode\"><arg type=\"o\" direction=\"in\"/><arg type=\"s\" direction=\"out\"/></method>"
    "<method name=\"DisplayPinCode\"><arg type=\"o\" direction=\"in\"/><arg type=\"s\" direction=\"in\"/></method>"
    "<method name=\"RequestPasskey\"><arg type=\"o\" direction=\"in\"/><arg type=\"u\" direction=\"out\"/></method>"
    "<method name=\"DisplayPasskey\"><arg type=\"o\" direction=\"in\"/><arg type=\"u\" direction=\"in\"/><arg type=\"q\" direction=\"in\"/></method>"
    "<method name=\"RequestConfirmation\"><arg type=\"o\" direction=\"in\"/><arg type=\"u\" direction=\"in\"/></method>"
    "<method name=\"RequestAuthorization\"><arg type=\"o\" direction=\"in\"/></method>"
    "<method name=\"AuthorizeService\"><arg type=\"o\" direction=\"in\"/><arg type=\"s\" direction=\"in\"/></method>"
    "<method name=\"Cancel\"/>"
    "</interface></node>";

typedef struct {
    char *mac, *path, *name, *real_name, *icon;
    gboolean named, pairable, paired, connected;
    int battery; /* -1 if none */
    int rssi;
} BtDev;

typedef struct {
    GtkWidget *sw, *status, *list, *scan_btn;
    gboolean scanning, show_nearby, show_unnamed, auto_scanned;
    char *adapter_path;
    guint agent_reg, scan_timer;
    GHashTable *known_names;
    GHashTable *seen; /* mac -> BtDev* */
    gboolean last_powered, last_disc;
    GPtrArray *last_devs;
} BtPanel;

static BtPanel *G_BT = NULL;

static void btdev_free(gpointer p) {
    BtDev *d = p; if (!d) return;
    g_free(d->mac); g_free(d->path); g_free(d->name); g_free(d->real_name); g_free(d->icon); g_free(d);
}
static BtDev *btdev_dup(const BtDev *s) {
    BtDev *d = g_new0(BtDev, 1);
    d->mac = g_strdup(s->mac); d->path = g_strdup(s->path); d->name = g_strdup(s->name);
    d->real_name = g_strdup(s->real_name); d->icon = g_strdup(s->icon);
    d->named = s->named; d->pairable = s->pairable; d->paired = s->paired;
    d->connected = s->connected; d->battery = s->battery; d->rssi = s->rssi;
    return d;
}

static gboolean bt_is_mac(const char *text, const char *mac) {
    if (!text || !*text) return TRUE;
    if (mac && *mac) {
        char *a = g_ascii_strup(text, -1), *b = g_ascii_strup(mac, -1);
        g_strdelimit(a, "-", ':'); g_strdelimit(b, "-", ':');
        gboolean eq = strcmp(a, b) == 0;
        g_free(a); g_free(b);
        if (eq) return TRUE;
    }
    if (strlen(text) != 17) return FALSE;
    for (int i = 0; i < 17; i++) {
        if ((i + 1) % 3 == 0) { if (text[i] != ':' && text[i] != '-') return FALSE; }
        else if (!isxdigit((unsigned char)text[i])) return FALSE;
    }
    return TRUE;
}

static gunichar bt_icon_cp(const char *icon) {
    if (!icon) return 0xF00AF;
    if (strcmp(icon, "audio-headset") == 0 || strcmp(icon, "audio-headphones") == 0) return 0xF02CB;
    if (strcmp(icon, "audio-speakers") == 0 || strcmp(icon, "audio-card") == 0) return 0xF04C3;
    if (strcmp(icon, "input-mouse") == 0) return 0xF037D;
    if (strcmp(icon, "input-keyboard") == 0) return 0xF030C;
    if (strcmp(icon, "input-gaming") == 0) return 0xF0EB5;
    if (strcmp(icon, "phone") == 0) return 0xF011C;
    if (strcmp(icon, "computer") == 0) return 0xF0379;
    if (strcmp(icon, "multimedia-player") == 0) return 0xF0387;
    if (strcmp(icon, "video-display") == 0) return 0xF0379;
    if (strcmp(icon, "watch") == 0) return 0xF0563;
    return 0xF00AF;
}

static int cmp_bt(const void *a, const void *b) {
    const BtDev *da = *(const BtDev *const *)a, *db = *(const BtDev *const *)b;
    if (da->connected != db->connected) return db->connected - da->connected;
    if (da->paired != db->paired) return db->paired - da->paired;
    if (da->named != db->named) return db->named - da->named;
    if (da->pairable != db->pairable) return db->pairable - da->pairable;
    if (!da->paired && da->rssi != db->rssi) return db->rssi - da->rssi;
    return g_ascii_strcasecmp(da->name, db->name);
}

static void bt_agent_call(GDBusConnection *c, const char *s, const char *p, const char *iface,
                          const char *method, GVariant *params, GDBusMethodInvocation *inv, gpointer d) {
    if (strcmp(method, "RequestPinCode") == 0) g_dbus_method_invocation_return_value(inv, g_variant_new("(s)", "0000"));
    else if (strcmp(method, "RequestPasskey") == 0) g_dbus_method_invocation_return_value(inv, g_variant_new("(u)", 0));
    else g_dbus_method_invocation_return_value(inv, NULL);
}

static const GDBusInterfaceVTable BT_VT = { bt_agent_call, NULL, NULL, {0} };

static gboolean bt_reg_done(gpointer data) { G_BT->agent_reg = GPOINTER_TO_UINT(data); return G_SOURCE_REMOVE; }

static gpointer bt_reg_agent_bg(gpointer d) {
    GDBusConnection *bus = sys_bus();
    if (!bus) return NULL;
    GDBusNodeInfo *ni = g_dbus_node_info_new_for_xml(BT_AGENT_XML, NULL);
    if (!ni) return NULL;
    guint rid = g_dbus_connection_register_object(bus, BT_AGENT_PATH, ni->interfaces[0], &BT_VT, NULL, NULL, NULL);
    g_dbus_node_info_unref(ni);
    if (!rid) return NULL;
    GVariant *r1 = g_dbus_connection_call_sync(bus, "org.bluez", "/org/bluez", "org.bluez.AgentManager1",
        "RegisterAgent", g_variant_new("(os)", BT_AGENT_PATH, "NoInputNoOutput"),
        NULL, G_DBUS_CALL_FLAGS_NONE, 2000, NULL, NULL);
    if (r1) g_variant_unref(r1);
    GVariant *r2 = g_dbus_connection_call_sync(bus, "org.bluez", "/org/bluez", "org.bluez.AgentManager1",
        "RequestDefaultAgent", g_variant_new("(o)", BT_AGENT_PATH),
        NULL, G_DBUS_CALL_FLAGS_NONE, 2000, NULL, NULL);
    if (r2) g_variant_unref(r2);
    g_idle_add(bt_reg_done, GUINT_TO_POINTER(rid));
    return NULL;
}

static void bt_cleanup(void) {
    if (!G_BT) return;
    GDBusConnection *bus = sys_bus();
    if (G_BT->scanning && G_BT->adapter_path && bus) {
        GVariant *r = g_dbus_connection_call_sync(bus, "org.bluez", G_BT->adapter_path, "org.bluez.Adapter1",
            "StopDiscovery", NULL, NULL, G_DBUS_CALL_FLAGS_NONE, 800, NULL, NULL);
        if (r) g_variant_unref(r);
    }
    if (G_BT->agent_reg && bus) {
        GVariant *r = g_dbus_connection_call_sync(bus, "org.bluez", "/org/bluez", "org.bluez.AgentManager1",
            "UnregisterAgent", g_variant_new("(o)", BT_AGENT_PATH), NULL, G_DBUS_CALL_FLAGS_NONE, 800, NULL, NULL);
        if (r) g_variant_unref(r);
        g_dbus_connection_unregister_object(bus, G_BT->agent_reg);
        G_BT->agent_reg = 0;
    }
}

static void bt_refresh(void);
static void bt_show(gboolean powered, gboolean disc, GPtrArray *devs, gboolean live);
static void bt_stop_scan(void);
static void bt_toggle_scan(GtkButton *b, gpointer d);

static gboolean bt_refresh_once(gpointer d) { bt_refresh(); return G_SOURCE_REMOVE; }

static gboolean on_bt_power(GtkToggleButton *tb, gpointer d) {
    gboolean state = gtk_toggle_button_get_active(tb);
    GtkWidget *knob = g_object_get_data(G_OBJECT(tb), "knob");
    if (knob) gtk_widget_set_halign(knob, state ? GTK_ALIGN_END : GTK_ALIGN_START);
    if (!state) bt_stop_scan();
    const char *argv[] = {"bluetoothctl","power",state?"on":"off",NULL};
    spawn_detached(argv);
    g_timeout_add(900, bt_refresh_once, NULL);
    return FALSE;
}

static gpointer bt_stop_bg(gpointer data) {
    char *path = data;
    GDBusConnection *bus = sys_bus();
    if (bus && path) {
        GVariant *r = g_dbus_connection_call_sync(bus, "org.bluez", path, "org.bluez.Adapter1",
            "StopDiscovery", NULL, NULL, G_DBUS_CALL_FLAGS_NONE, 1500, NULL, NULL);
        if (r) g_variant_unref(r);
    }
    g_free(path);
    return NULL;
}

static void bt_stop_scan(void) {
    if (G_BT->scan_timer) { g_source_remove(G_BT->scan_timer); G_BT->scan_timer = 0; }
    gboolean was = G_BT->scanning;
    G_BT->scanning = FALSE;
    gtk_button_set_label(GTK_BUTTON(G_BT->scan_btn), "Scan for devices");
    if (was && G_BT->adapter_path) bg_spawn(bt_stop_bg, g_strdup(G_BT->adapter_path));
}

static gboolean bt_scan_timeout(gpointer d) { G_BT->scan_timer = 0; bt_stop_scan(); return G_SOURCE_REMOVE; }

static gpointer bt_start_bg(gpointer data) {
    char *path = data;
    GDBusConnection *bus = sys_bus();
    if (bus && path) {
        GVariant *r = g_dbus_connection_call_sync(bus, "org.bluez", path, "org.bluez.Adapter1",
            "StartDiscovery", NULL, NULL, G_DBUS_CALL_FLAGS_NONE, 2000, NULL, NULL);
        if (r) g_variant_unref(r);
    }
    g_free(path);
    return NULL;
}

static void bt_toggle_scan(GtkButton *b, gpointer d) {
    if (G_BT->scanning) { bt_stop_scan(); return; }
    G_BT->scanning = TRUE; G_BT->show_nearby = TRUE;
    gtk_button_set_label(GTK_BUTTON(G_BT->scan_btn), "Stop scanning");
    gtk_label_set_text(GTK_LABEL(G_BT->status), "Scanning for nearby devices…");
    bg_spawn(bt_start_bg, g_strdup(G_BT->adapter_path));
    if (G_BT->scan_timer) g_source_remove(G_BT->scan_timer);
    G_BT->scan_timer = g_timeout_add_seconds(25, bt_scan_timeout, NULL);
}

static gboolean bt_auto_scan_cb(gpointer d) {
    if (!G_BT->scanning) bt_toggle_scan(NULL, NULL);
    return G_SOURCE_REMOVE;
}

static void bt_act(const char *what, const char *mac) {
    if (strcmp(what, "remove") == 0) {
        g_hash_table_remove(G_BT->seen, mac);
        g_hash_table_remove(G_BT->known_names, mac);
    }
    char *s = g_strdup_printf("%s…", what);
    s[0] = (char)toupper((unsigned char)s[0]);
    gtk_label_set_text(GTK_LABEL(G_BT->status), s); g_free(s);
    const char *argv[] = {"bluetoothctl", what, mac, NULL};
    spawn_detached(argv);
    g_timeout_add(1200, bt_refresh_once, NULL);
}

static void on_bt_disc(GtkButton *b, gpointer m) { bt_act("disconnect", m); }
static void on_bt_conn(GtkButton *b, gpointer m) { bt_act("connect", m); }
static void on_bt_rem(GtkButton *b, gpointer m)  { bt_act("remove", m); }

static gpointer bt_pair_bg(gpointer data) {
    char *mac = data;
    BtDev *dev = g_hash_table_lookup(G_BT->seen, mac);
    GDBusConnection *bus = sys_bus();
    if (dev && dev->path && bus) {
        GVariant *r = g_dbus_connection_call_sync(bus, "org.bluez", dev->path, "org.bluez.Device1",
            "Pair", NULL, NULL, G_DBUS_CALL_FLAGS_NONE, 25000, NULL, NULL);
        if (r) g_variant_unref(r);
        r = g_dbus_connection_call_sync(bus, "org.bluez", dev->path, "org.freedesktop.DBus.Properties",
            "Set", g_variant_new("(ssv)", "org.bluez.Device1", "Trusted", g_variant_new_boolean(TRUE)),
            NULL, G_DBUS_CALL_FLAGS_NONE, 3000, NULL, NULL);
        if (r) g_variant_unref(r);
        r = g_dbus_connection_call_sync(bus, "org.bluez", dev->path, "org.bluez.Device1",
            "Connect", NULL, NULL, G_DBUS_CALL_FLAGS_NONE, 20000, NULL, NULL);
        if (r) g_variant_unref(r);
    }
    g_free(mac);
    g_idle_add(bt_refresh_once, NULL);
    return NULL;
}

static void on_bt_pair(GtkButton *b, gpointer m) {
    bt_stop_scan();
    gtk_label_set_text(GTK_LABEL(G_BT->status), "Pairing & connecting…");
    bg_spawn(bt_pair_bg, g_strdup((const char *)m));
}

static void on_bt_toggle_beacons(GtkButton *b, gpointer d) {
    G_BT->show_unnamed = !G_BT->show_unnamed;
    if (G_BT->last_devs) bt_show(G_BT->last_powered, G_BT->last_disc, G_BT->last_devs, FALSE);
}
static void on_bt_settings(GtkButton *b, gpointer d) {
    const char *argv[] = {"uwsm","app","--","blueman-manager",NULL};
    spawn_detached(argv); panel_quit();
}

static void bt_add_row(BtDev *d) {
    GtkWidget *row = mk_box(GTK_ORIENTATION_HORIZONTAL, 10);
    gtk_widget_add_css_class(row, "row");
    if (d->connected) gtk_widget_add_css_class(row, "active");
    char *ic = unichar_str(bt_icon_cp(d->icon));
    gtk_box_append(GTK_BOX(row), lbl(ic, "icon", NULL, 0)); g_free(ic);
    GtkWidget *txt = mk_box(GTK_ORIENTATION_VERTICAL, 0);
    gtk_widget_set_hexpand(txt, TRUE);
    GtkWidget *nl = lbl(d->name, NULL, NULL, 0);
    gtk_label_set_ellipsize(GTK_LABEL(nl), PANGO_ELLIPSIZE_END);
    gtk_label_set_max_width_chars(GTK_LABEL(nl), 24);
    gtk_box_append(GTK_BOX(txt), nl);
    GString *sub = g_string_new(d->connected ? "Connected" : (d->paired ? "Paired" : "Available"));
    if (!d->named) g_string_append_printf(sub, " · %s", d->mac);
    if (d->battery >= 0) g_string_append_printf(sub, " · %d%%", d->battery);
    gtk_box_append(GTK_BOX(txt), lbl(sub->str, "dim", NULL, 0));
    g_string_free(sub, TRUE);
    gtk_box_append(GTK_BOX(row), txt);

    char *mc = g_strdup(d->mac);
    if (d->connected) {
        GtkWidget *btn = mk_btn("Disconnect", "pillbtn", NULL, G_CALLBACK(on_bt_disc), mc);
        g_object_set_data_full(G_OBJECT(btn), "mac", mc, g_free);
        gtk_box_append(GTK_BOX(row), btn);
    } else if (d->paired) {
        GtkWidget *b1 = mk_btn("Connect", "pillbtn", NULL, G_CALLBACK(on_bt_conn), mc);
        g_object_set_data_full(G_OBJECT(b1), "mac", mc, g_free);
        char *tr = unichar_str(0xF01B4);
        char *mc2 = g_strdup(d->mac);
        GtkWidget *b2 = mk_btn(tr, "flat-btn", "glyph-btn", G_CALLBACK(on_bt_rem), mc2);
        g_object_set_data_full(G_OBJECT(b2), "mac2", mc2, g_free);
        g_free(tr);
        gtk_box_append(GTK_BOX(row), b1);
        gtk_box_append(GTK_BOX(row), b2);
    } else {
        GtkWidget *btn = mk_btn("Pair", "pillbtn", NULL, G_CALLBACK(on_bt_pair), mc);
        g_object_set_data_full(G_OBJECT(btn), "mac", mc, g_free);
        gtk_box_append(GTK_BOX(row), btn);
    }
    gtk_box_append(GTK_BOX(G_BT->list), row);
}

static void bt_show(gboolean powered, gboolean disc, GPtrArray *devs, gboolean live) {
    if (disc) G_BT->show_nearby = TRUE;
    G_BT->last_powered = powered; G_BT->last_disc = disc;

    psw_set_active(G_BT->sw, powered, G_CALLBACK(on_bt_power));
    gtk_widget_set_sensitive(G_BT->scan_btn, powered);
    clear_box(G_BT->list);
    if (!powered) { gtk_label_set_text(GTK_LABEL(G_BT->status), "Bluetooth is off"); return; }

    GPtrArray *mine = g_ptr_array_new(), *main_nb = g_ptr_array_new(), *beacons = g_ptr_array_new();
    int n_conn = 0;
    for (guint i = 0; i < devs->len; i++) {
        BtDev *d = g_ptr_array_index(devs, i);
        if (d->connected || d->paired) { g_ptr_array_add(mine, d); if (d->connected) n_conn++; }
        else if (d->pairable) g_ptr_array_add(main_nb, d);
        else g_ptr_array_add(beacons, d);
    }
    if (live && !G_BT->auto_scanned && n_conn == 0 && !disc) {
        G_BT->auto_scanned = TRUE;
        g_idle_add(bt_auto_scan_cb, NULL);
    }
    char *st = (G_BT->scanning || disc)
        ? (n_conn ? g_strdup_printf("%d connected · scanning…", n_conn) : g_strdup("Scanning for nearby devices…"))
        : (n_conn ? g_strdup_printf("%d connected", n_conn) : g_strdup("No device connected"));
    gtk_label_set_text(GTK_LABEL(G_BT->status), st); g_free(st);

    if (mine->len > 0) {
        gtk_box_append(GTK_BOX(G_BT->list), lbl("MY DEVICES", "section", NULL, 0));
        for (guint i = 0; i < mine->len; i++) bt_add_row(g_ptr_array_index(mine, i));
    }
    gboolean show_avail = G_BT->show_nearby || G_BT->scanning || disc || main_nb->len > 0;
    if (show_avail && (main_nb->len > 0 || G_BT->scanning || disc || (G_BT->show_unnamed && beacons->len > 0))) {
        gtk_box_append(GTK_BOX(G_BT->list), lbl("NEARBY DEVICES", "section", NULL, 0));
        for (guint i = 0; i < main_nb->len; i++) bt_add_row(g_ptr_array_index(main_nb, i));
        if (main_nb->len == 0 && !(G_BT->show_unnamed && beacons->len > 0)) {
            gtk_box_append(GTK_BOX(G_BT->list), lbl(
                (G_BT->scanning || disc) ? "Searching for devices in pairing mode…"
                : "No pairable devices found nearby.\nPut your device in pairing mode and click Scan.", "dim", NULL, 0));
        }
        if (beacons->len > 0) {
            if (G_BT->show_unnamed) for (guint i = 0; i < beacons->len; i++) bt_add_row(g_ptr_array_index(beacons, i));
            char *tl = g_strdup_printf("%s %u background beacons", G_BT->show_unnamed ? "Hide" : "Show", beacons->len);
            GtkWidget *tb = mk_btn(tl, "flat-btn", NULL, G_CALLBACK(on_bt_toggle_beacons), NULL);
            g_free(tl);
            gtk_widget_set_halign(tb, GTK_ALIGN_START);
            gtk_box_append(GTK_BOX(G_BT->list), tb);
        }
    } else if (mine->len == 0) {
        gtk_box_append(GTK_BOX(G_BT->list), lbl("No paired devices yet.\nPut your device in pairing mode and click Scan.", "dim", NULL, 0));
    }
    g_ptr_array_free(mine, TRUE); g_ptr_array_free(main_nb, TRUE); g_ptr_array_free(beacons, TRUE);
}

typedef struct { gboolean powered, disc; char *adapter; GPtrArray *devs; } BtSnap;

static gboolean bt_apply_ui(gpointer data) {
    BtSnap *sn = data;
    if (sn->adapter) { g_free(G_BT->adapter_path); G_BT->adapter_path = sn->adapter; }
    GHashTable *live_macs = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, NULL);
    for (guint i = 0; i < sn->devs->len; i++) {
        BtDev *d = g_ptr_array_index(sn->devs, i);
        g_hash_table_insert(live_macs, g_strdup(d->mac), GINT_TO_POINTER(1));
        if (d->real_name && *d->real_name)
            g_hash_table_insert(G_BT->known_names, g_strdup(d->mac), g_strdup(d->real_name));
        g_hash_table_insert(G_BT->seen, g_strdup(d->mac), btdev_dup(d));
    }
    GHashTableIter it; gpointer k, v;
    g_hash_table_iter_init(&it, G_BT->seen);
    while (g_hash_table_iter_next(&it, &k, &v)) {
        BtDev *prev = v;
        if (!g_hash_table_contains(live_macs, k) && !prev->paired && !prev->connected)
            g_ptr_array_add(sn->devs, btdev_dup(prev));
    }
    g_hash_table_destroy(live_macs);
    g_ptr_array_sort(sn->devs, cmp_bt);
    if (G_BT->last_devs) g_ptr_array_free(G_BT->last_devs, TRUE);
    G_BT->last_devs = sn->devs;
    bt_show(sn->powered, sn->disc, sn->devs, TRUE);
    g_free(sn);
    return G_SOURCE_REMOVE;
}

static gpointer bt_gather_bg(gpointer data) {
    BtSnap *sn = g_new0(BtSnap, 1);
    sn->devs = g_ptr_array_new_with_free_func(btdev_free);
    GDBusConnection *bus = sys_bus();
    if (bus) {
        GVariant *res = g_dbus_connection_call_sync(bus, "org.bluez", "/", "org.freedesktop.DBus.ObjectManager",
            "GetManagedObjects", NULL, G_VARIANT_TYPE("(a{oa{sa{sv}}})"),
            G_DBUS_CALL_FLAGS_NONE, 2500, NULL, NULL);
        if (res) {
            GVariantIter *obj_iter = NULL;
            g_variant_get(res, "(a{oa{sa{sv}}})", &obj_iter);
            const char *path = NULL;
            GVariantIter *iface_iter = NULL;
            while (g_variant_iter_loop(obj_iter, "{&oa{sa{sv}}}", &path, &iface_iter)) {
                const char *iface = NULL;
                GVariantIter *prop_iter = NULL;
                BtDev *dev = NULL;
                int bat = -1;
                while (g_variant_iter_loop(iface_iter, "{&sa{sv}}", &iface, &prop_iter)) {
                    const char *pk = NULL; GVariant *pv = NULL;
                    if (strcmp(iface, "org.bluez.Adapter1") == 0 && !sn->adapter) {
                        sn->adapter = g_strdup(path);
                        while (g_variant_iter_loop(prop_iter, "{&sv}", &pk, &pv)) {
                            if (strcmp(pk, "Powered") == 0) sn->powered = g_variant_get_boolean(pv);
                            else if (strcmp(pk, "Discovering") == 0) sn->disc = g_variant_get_boolean(pv);
                        }
                    } else if (strcmp(iface, "org.bluez.Device1") == 0) {
                        dev = g_new0(BtDev, 1);
                        dev->path = g_strdup(path); dev->battery = -1; dev->rssi = -999;
                        char *raw_name = NULL, *raw_alias = NULL, *addr_type = NULL;
                        while (g_variant_iter_loop(prop_iter, "{&sv}", &pk, &pv)) {
                            if (strcmp(pk, "Address") == 0) dev->mac = g_strdup(g_variant_get_string(pv, NULL));
                            else if (strcmp(pk, "Name") == 0) raw_name = g_strdup(g_variant_get_string(pv, NULL));
                            else if (strcmp(pk, "Alias") == 0) raw_alias = g_strdup(g_variant_get_string(pv, NULL));
                            else if (strcmp(pk, "Paired") == 0) dev->paired = g_variant_get_boolean(pv);
                            else if (strcmp(pk, "Connected") == 0) dev->connected = g_variant_get_boolean(pv);
                            else if (strcmp(pk, "Icon") == 0) dev->icon = g_strdup(g_variant_get_string(pv, NULL));
                            else if (strcmp(pk, "RSSI") == 0) dev->rssi = g_variant_get_int16(pv);
                            else if (strcmp(pk, "AddressType") == 0) addr_type = g_strdup(g_variant_get_string(pv, NULL));
                        }
                        if (dev->mac && *dev->mac) {
                            const char *disp = NULL;
                            if (raw_alias && !bt_is_mac(raw_alias, dev->mac)) disp = raw_alias;
                            else if (raw_name && !bt_is_mac(raw_name, dev->mac)) disp = raw_name;
                            if (disp) dev->real_name = g_strdup(disp);
                            dev->named = (disp != NULL);
                            dev->name = disp ? g_strdup(disp) : g_strdup_printf("Device (%s)", strlen(dev->mac) >= 5 ? dev->mac + strlen(dev->mac) - 5 : dev->mac);
                            gboolean is_random = addr_type && strcmp(addr_type, "random") == 0;
                            dev->pairable = dev->named || dev->paired || dev->connected || !is_random;
                        }
                        g_free(raw_name); g_free(raw_alias); g_free(addr_type);
                    } else if (strcmp(iface, "org.bluez.Battery1") == 0) {
                        while (g_variant_iter_loop(prop_iter, "{&sv}", &pk, &pv)) {
                            if (strcmp(pk, "Percentage") == 0) bat = (int)g_variant_get_byte(pv);
                        }
                    }
                }
                if (dev) {
                    if (dev->mac && *dev->mac) {
                        if (bat >= 0) dev->battery = bat;
                        g_ptr_array_add(sn->devs, dev);
                    } else btdev_free(dev);
                }
            }
            g_variant_iter_free(obj_iter);
            g_variant_unref(res);
        }
    }
    g_idle_add(bt_apply_ui, sn);
    return NULL;
}

static void bt_refresh(void) { bg_spawn(bt_gather_bg, NULL); }
static gboolean bt_tick(gpointer d) { bt_refresh(); return G_SOURCE_CONTINUE; }

static GtkWidget *build_bluetooth(int *out_width, gboolean *out_center) {
    *out_width = 390; *out_center = FALSE;
    BtPanel *bp = g_new0(BtPanel, 1);
    G_BT = bp;
    bp->adapter_path = g_strdup("/org/bluez/hci0");
    bp->known_names = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, g_free);
    bp->seen = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, btdev_free);

    GtkWidget *root = mk_box(GTK_ORIENTATION_VERTICAL, 10);
    GtkWidget *head = mk_box(GTK_ORIENTATION_HORIZONTAL, 8);
    char *ic = unichar_str(0xF00AF);
    gtk_box_append(GTK_BOX(head), lbl(ic, "icon", NULL, 0)); g_free(ic);
    GtkWidget *tl = lbl("Bluetooth", "title", NULL, 0); gtk_widget_set_hexpand(tl, TRUE);
    gtk_box_append(GTK_BOX(head), tl);
    bp->sw = mk_switch(G_CALLBACK(on_bt_power), NULL);
    gtk_box_append(GTK_BOX(head), bp->sw);
    gtk_box_append(GTK_BOX(root), head);

    bp->status = lbl("Loading devices…", "dim", NULL, 0);
    gtk_box_append(GTK_BOX(root), bp->status);
    GtkWidget *sc = gtk_scrolled_window_new();
    gtk_scrolled_window_set_min_content_height(GTK_SCROLLED_WINDOW(sc), 120);
    gtk_scrolled_window_set_max_content_height(GTK_SCROLLED_WINDOW(sc), 400);
    gtk_scrolled_window_set_propagate_natural_height(GTK_SCROLLED_WINDOW(sc), TRUE);
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(sc), GTK_POLICY_NEVER, GTK_POLICY_AUTOMATIC);
    bp->list = mk_box(GTK_ORIENTATION_VERTICAL, 6);
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(sc), bp->list);
    gtk_box_append(GTK_BOX(root), sc);

    GtkWidget *foot = mk_box(GTK_ORIENTATION_HORIZONTAL, 8);
    bp->scan_btn = mk_btn("Scan for devices", "pillbtn", NULL, G_CALLBACK(bt_toggle_scan), NULL);
    gtk_box_append(GTK_BOX(foot), bp->scan_btn);
    GtkWidget *sp = mk_box(GTK_ORIENTATION_HORIZONTAL, 0); gtk_widget_set_hexpand(sp, TRUE);
    gtk_box_append(GTK_BOX(foot), sp);
    gtk_box_append(GTK_BOX(foot), mk_btn("Settings…", "flat-btn", NULL, G_CALLBACK(on_bt_settings), NULL));
    gtk_box_append(GTK_BOX(root), foot);

    g_ptr_array_add(G_ON_CLOSE, bt_cleanup);

    /* Load cached devices immediately */
    char *cp = g_build_filename(G_CACHE_DIR, "panel-bluetooth.json", NULL);
    JsonParser *jp = json_parser_new();
    if (json_parser_load_from_file(jp, cp, NULL)) {
        JsonNode *rn = json_parser_get_root(jp);
        if (rn && JSON_NODE_HOLDS_ARRAY(rn) && json_array_get_length(json_node_get_array(rn)) >= 2) {
            JsonArray *top = json_node_get_array(rn);
            gboolean pwr = json_array_get_boolean_element(top, 0);
            JsonArray *arr = json_array_get_array_element(top, 1);
            GPtrArray *devs = g_ptr_array_new_with_free_func(btdev_free);
            for (guint i = 0; i < json_array_get_length(arr); i++) {
                JsonObject *o = json_array_get_object_element(arr, i);
                BtDev *d = g_new0(BtDev, 1);
                d->mac = g_strdup(json_object_get_string_member(o, "mac"));
                d->name = g_strdup(json_object_get_string_member(o, "name"));
                d->named = !bt_is_mac(d->name, d->mac);
                d->paired = json_object_has_member(o, "paired") && json_object_get_boolean_member(o, "paired");
                d->connected = json_object_has_member(o, "connected") && json_object_get_boolean_member(o, "connected");
                d->icon = json_object_has_member(o, "icon") ? g_strdup(json_object_get_string_member(o, "icon")) : g_strdup("");
                d->battery = -1;
                if (json_object_has_member(o, "battery") && !json_object_get_null_member(o, "battery")) {
                    const char *bs = json_object_get_string_member(o, "battery");
                    if (bs && *bs) d->battery = atoi(bs);
                }
                g_ptr_array_add(devs, d);
            }
            bp->last_devs = devs;
            bt_show(pwr, FALSE, devs, FALSE);
        }
    }
    g_object_unref(jp); g_free(cp);

    bg_spawn(bt_reg_agent_bg, NULL);
    bt_refresh();
    g_timeout_add(1500, bt_tick, NULL);
    return root;
}

/* ============================================================================
 * Window shell + main()
 * ========================================================================== */
static void on_backdrop_press(GtkGestureClick *g, int n, double x, double y, gpointer d) { panel_quit(); }
static gboolean on_esc(GtkEventControllerKey *c, guint kv, guint kc, GdkModifierType st, gpointer d) {
    if (kv == GDK_KEY_Escape) { panel_quit(); return TRUE; }
    return FALSE;
}

static void on_activate(GtkApplication *app, gpointer data) {
    G_APP = app;
    char *css = build_css();
    GtkCssProvider *prov = gtk_css_provider_new();
    gtk_css_provider_load_from_string(prov, css);
    gtk_style_context_add_provider_for_display(gdk_display_get_default(),
                                               GTK_STYLE_PROVIDER(prov),
                                               GTK_STYLE_PROVIDER_PRIORITY_APPLICATION);
    g_object_unref(prov);
    g_free(css);

    int width = 380;
    gboolean center = TRUE;
    GtkWidget *content = NULL;
    if (strcmp(G_PANEL_NAME, "system") == 0)         content = build_system(&width, &center);
    else if (strcmp(G_PANEL_NAME, "audio") == 0)     content = build_audio(&width, &center);
    else if (strcmp(G_PANEL_NAME, "media") == 0)     content = build_media(&width, &center);
    else if (strcmp(G_PANEL_NAME, "network") == 0)   content = build_network(&width, &center);
    else if (strcmp(G_PANEL_NAME, "bluetooth") == 0) content = build_bluetooth(&width, &center);
    else                                              content = build_calendar(&width, &center);

    GtkWidget *win = gtk_application_window_new(app);
    gtk_widget_add_css_class(win, "panel");
    gtk_layer_init_for_window(GTK_WINDOW(win));
    gtk_layer_set_namespace(GTK_WINDOW(win), "desktop-panel");
    gtk_layer_set_layer(GTK_WINDOW(win), GTK_LAYER_SHELL_LAYER_TOP);
    gtk_layer_set_keyboard_mode(GTK_WINDOW(win), GTK_LAYER_SHELL_KEYBOARD_MODE_EXCLUSIVE);
    gtk_layer_set_anchor(GTK_WINDOW(win), GTK_LAYER_SHELL_EDGE_TOP, TRUE);
    gtk_layer_set_anchor(GTK_WINDOW(win), GTK_LAYER_SHELL_EDGE_BOTTOM, TRUE);
    gtk_layer_set_anchor(GTK_WINDOW(win), GTK_LAYER_SHELL_EDGE_LEFT, TRUE);
    gtk_layer_set_anchor(GTK_WINDOW(win), GTK_LAYER_SHELL_EDGE_RIGHT, TRUE);

    char *posf = g_build_filename(G_CACHE_DIR, "bar-position", NULL);
    char *pos = read_file_trimmed(posf); g_free(posf);

    GtkWidget *overlay = gtk_overlay_new();
    GtkWidget *backdrop = mk_box(GTK_ORIENTATION_VERTICAL, 0);
    gtk_widget_set_hexpand(backdrop, TRUE);
    gtk_widget_set_vexpand(backdrop, TRUE);
    gtk_widget_add_css_class(backdrop, "backdrop");
    GtkGesture *bc = gtk_gesture_click_new();
    gtk_gesture_single_set_button(GTK_GESTURE_SINGLE(bc), 0);
    g_signal_connect(bc, "pressed", G_CALLBACK(on_backdrop_press), NULL);
    gtk_widget_add_controller(backdrop, GTK_EVENT_CONTROLLER(bc));
    gtk_overlay_set_child(GTK_OVERLAY(overlay), backdrop);

    GtkWidget *card = mk_box(GTK_ORIENTATION_VERTICAL, 0);
    gtk_widget_set_valign(card, GTK_ALIGN_START);
    gtk_widget_add_css_class(card, "card");
    gtk_widget_set_size_request(card, width, -1);
    gtk_box_append(GTK_BOX(card), content);
    GtkGesture *cc = gtk_gesture_click_new();
    gtk_gesture_single_set_button(GTK_GESTURE_SINGLE(cc), 0);
    gtk_widget_add_controller(card, GTK_EVENT_CONTROLLER(cc));

    if (pos && strcmp(pos, "left") == 0) {
        gtk_widget_set_halign(card, GTK_ALIGN_START);
        gtk_widget_set_margin_start(card, 8);
        gtk_widget_set_margin_top(card, 10);
    } else {
        gtk_widget_set_margin_top(card, 6);
        if (!center) {
            gtk_widget_set_halign(card, GTK_ALIGN_END);
            gtk_widget_set_margin_end(card, 10);
        } else {
            gtk_widget_set_halign(card, GTK_ALIGN_CENTER);
        }
    }
    g_free(pos);
    gtk_overlay_add_overlay(GTK_OVERLAY(overlay), card);
    gtk_window_set_child(GTK_WINDOW(win), overlay);

    GtkEventController *kc = gtk_event_controller_key_new();
    g_signal_connect(kc, "key-pressed", G_CALLBACK(on_esc), NULL);
    gtk_widget_add_controller(win, kc);
    gtk_window_present(GTK_WINDOW(win));
}

int main(int argc, char **argv) {
    unsetenv("LD_PRELOAD");
    G_PANEL_NAME = g_strdup(argc > 1 ? argv[1] : "calendar");
    G_HOME = g_strdup(g_get_home_dir());
    G_CACHE_DIR = g_build_filename(G_HOME, ".cache/desktop-studio", NULL);
    G_ON_CLOSE = g_ptr_array_new();

    const char *rt = g_getenv("XDG_RUNTIME_DIR");
    if (!rt || !*rt) rt = "/tmp";
    char *run = g_build_filename(rt, "desktop-panels", NULL);
    g_mkdir_with_parents(run, 0755);
    G_PIDF = g_build_filename(run, "panel.pid", NULL);
    g_free(run);

    /* Toggle logic matching panel.py */
    char *old = NULL;
    if (g_file_get_contents(G_PIDF, &old, NULL, NULL)) {
        char **parts = g_strsplit(g_strstrip(old), " ", 2);
        if (parts[0] && parts[1]) {
            int pid = atoi(parts[0]);
            if (pid > 0) kill(pid, SIGTERM);
            if (strcmp(parts[1], G_PANEL_NAME) == 0) {
                unlink(G_PIDF);
                g_strfreev(parts); g_free(old);
                return 0;
            }
        }
        g_strfreev(parts); g_free(old);
    }
    char pbuf[128];
    snprintf(pbuf, sizeof(pbuf), "%d %s", (int)getpid(), G_PANEL_NAME);
    g_file_set_contents(G_PIDF, pbuf, -1, NULL);

    GtkApplication *app = gtk_application_new(NULL, G_APPLICATION_DEFAULT_FLAGS);
    g_signal_connect(app, "activate", G_CALLBACK(on_activate), NULL);
    g_unix_signal_add(SIGTERM, on_sigterm, NULL);
    int rc = g_application_run(G_APPLICATION(app), 0, NULL);
    panel_quit();
    g_object_unref(app);
    return rc;
}

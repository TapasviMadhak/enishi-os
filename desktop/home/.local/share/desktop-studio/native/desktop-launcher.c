#define _GNU_SOURCE
#include <gdk-pixbuf/gdk-pixbuf.h>
#include <gtk/gtk.h>
#include <gtk4-layer-shell.h>
#include <gio/gio.h>
#include <gio/gdesktopappinfo.h>
#include <glib-unix.h>
#include <json-glib/json-glib.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

typedef struct {
    const char *key;
    const char *label;
    gunichar    glyph;
    const char *cats; /* semicolon-wrapped e.g. ";Network;WebBrowser;" */
} CatSpec;

static const CatSpec CATS[] = {
    {"all",      "All apps",      0xF0D7C, NULL},
    {"pinned",   "Pinned",        0xF0403, NULL},
    {"frequent", "Frequent",      0xF0E5F, NULL},
    {"internet", "Internet",      0xF059F, ";Network;WebBrowser;Email;Chat;InstantMessaging;P2P;"},
    {"dev",      "Development",   0xF0169, ";Development;IDE;Debugger;RevisionControl;"},
    {"media",    "Music & video", 0xF075A, ";AudioVideo;Audio;Video;Music;Player;Recorder;"},
    {"graphics", "Graphics",      0xF02E9, ";Graphics;Photography;2DGraphics;3DGraphics;Viewer;RasterGraphics;"},
    {"office",   "Office",        0xF0219, ";Office;WordProcessor;Spreadsheet;Presentation;Calendar;"},
    {"games",    "Games",         0xF0EB5, ";Game;"},
    {"security", "Security",      0xF0483, ";Security;"},
    {"settings", "Settings",      0xF0493, ";Settings;DesktopSettings;HardwareSettings;"},
    {"system",   "System",        0xF0379, ";System;Monitor;TerminalEmulator;PackageManager;"},
    {"utils",    "Utilities",     0xF0AD7, ";Utility;Accessories;FileManager;TextEditor;Calculator;FileTools;"},
    {"other",    "Other",         0xF01D8, NULL},
};
static const int NUM_CATS = (int)(sizeof(CATS) / sizeof(CATS[0]));
static const int PRIORITY_IDX[] = {10, 8, 9, 4, 3, 5, 6, 7, 11, 12};

static const char *BASE_CSS =
    "window.launcher { background: transparent; }\n"
    ".backdrop { background: alpha(@surface_container_lowest, 0.72); }\n"
    ".backdrop.solid { background: alpha(@surface, 0.975); }\n"
    ".sheet { background: alpha(@surface, 0.97); border: 1px solid alpha(@outline_variant, 0.8);"
    "         border-radius: 26px; padding: 18px; font-family: \"Inter\", sans-serif; color: @on_surface; }\n"
    ".sheet.fullscreen { background: transparent; border: none; padding: 28px 40px; }\n"
    ".search { background: alpha(@surface_container_high, 0.95); color: @on_surface; border-radius: 16px;"
    "          border: 1px solid alpha(@outline_variant, 0.9); min-height: 44px; padding: 0 14px; font-size: 15px; }\n"
    ".search:focus-within { border-color: @primary; }\n"
    ".search entry, .search entry:focus { background: transparent; border: none; box-shadow: none; outline: none; padding: 0; font-size: 15px; color: @on_surface; }\n"
    ".search text { background: transparent; outline: none; border: none; }\n"
    ".search-glyph { font-family: \"JetBrainsMono Nerd Font\"; font-size: 16px; color: @on_surface_variant; }\n"
    ".opts-btn { font-family: \"JetBrainsMono Nerd Font\"; font-size: 16px; min-width: 36px; min-height: 36px; border-radius: 12px;"
    "            background: alpha(@surface_container_high, 0.8); color: @on_surface; border: 1px solid alpha(@outline_variant, 0.6); }\n"
    ".opts-btn:hover { background: alpha(@primary, 0.16); color: @primary; }\n"
    ".side { background: alpha(@surface_container, 0.75); border-radius: 18px; padding: 8px; }\n"
    ".catbtn { background: transparent; border: none; box-shadow: none; border-radius: 12px; padding: 7px 12px;"
    "          color: @on_surface_variant; font-weight: 600; }\n"
    ".catbtn:hover { background: alpha(@primary, 0.12); color: @on_surface; }\n"
    ".catbtn.on { background: @primary; color: @on_primary; }\n"
    ".catglyph { font-family: \"JetBrainsMono Nerd Font\"; font-size: 15px; min-width: 22px; }\n"
    ".count { font-size: 11px; opacity: 0.7; }\n"
    ".chip { background: alpha(@surface_container_high, 0.8); border-radius: 99px; padding: 4px 12px;"
    "        border: none; box-shadow: none; color: @on_surface_variant; font-weight: 600; }\n"
    ".chip.on { background: @primary; color: @on_primary; }\n"
    ".app { background: transparent; border: none; box-shadow: none; border-radius: 18px; padding: 10px 4px; color: @on_surface; }\n"
    ".app:hover, flowboxchild:focus .app, row:focus .app { background: alpha(@primary, 0.14); }\n"
    "flowboxchild, flowboxchild:selected, flowboxchild:focus { background: transparent; outline: none; border-radius: 18px; }\n"
    "flowboxchild:selected .app { background: alpha(@primary, 0.22); }\n"
    ".appname { font-size: 12.5px; font-weight: 500; }\n"
    ".applist .appname { font-size: 14px; }\n"
    ".appdesc { font-size: 11.5px; color: @on_surface_variant; }\n"
    ".heading { font-size: 22px; font-weight: 800; }\n"
    ".sub { color: @on_surface_variant; }\n"
    ".empty { color: @on_surface_variant; font-size: 15px; }\n"
    "scrollbar { background: transparent; border: none; padding: 2px; }\n"
    "scrollbar trough { background: transparent; border: none; min-width: 6px; }\n"
    "scrollbar slider { background: alpha(@primary, 0.55); min-width: 6px; min-height: 40px; border-radius: 99px; border: none; margin: 0; }\n"
    "scrollbar slider:hover { background: @primary; }\n"
    "list, row { background: transparent; }\n"
    "popover contents { background: @surface_container_high; color: @on_surface; border-radius: 14px; }\n"
    ".opt-title { font-weight: 700; color: @primary; font-size: 12px; margin-top: 6px; }\n";

typedef struct {
    GAppInfo *info;
    char     *id;
    char     *name;
    char     *name_lc;
    char     *desc;
    char     *hay_lc;
    char     *cat;
} AppEntry;

typedef struct {
    GtkApplication *app;
    GtkWidget      *win;
    GtkWidget      *search;
    GtkWidget      *side;
    GtkWidget      *chips;
    GtkWidget      *title;
    GtkWidget      *subtitle;
    GtkWidget      *scroller;
    GHashTable     *catbtns;
    GHashTable     *usage;   /* id -> gint* */
    GPtrArray      *pinned;  /* char* */
    GPtrArray      *apps;    /* AppEntry* */
    AppEntry       *first;
    char           *layout;
    char           *icon_size;
    char           *view;
    gboolean        categories;
    GHashTable     *icon_cache; /* icon_key -> file_path */
    gboolean        icon_cache_dirty;
    char           *icon_cache_path;
    GtkIconTheme   *theme_lazy;
    char           *cat;
    char           *pidf;
    char           *home;
    char           *conf_path;
    char           *usage_path;
    gboolean        suppress_opts;
} Launcher;

static Launcher *G = NULL;

static void app_entry_free(gpointer p) {
    AppEntry *e = p;
    if (!e) return;
    g_clear_object(&e->info);
    g_free(e->id);
    g_free(e->name);
    g_free(e->name_lc);
    g_free(e->desc);
    g_free(e->hay_lc);
    g_free(e->cat);
    g_free(e);
}

static char *unichar_str(gunichar c) {
    char buf[8];
    int n = g_unichar_to_utf8(c, buf);
    buf[n] = '\0';
    return g_strdup(buf);
}

static char *replace_all(const char *src, const char *needle, const char *rep) {
    if (!src || !needle || !rep || !*needle) return g_strdup(src ? src : "");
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

static char *build_css(const char *home) {
    GString *out = g_string_new(NULL);
    char *cpath = g_build_filename(home, ".config/waybar/colors.css", NULL);
    char *ctext = NULL;
    if (g_file_get_contents(cpath, &ctext, NULL, NULL) && ctext) {
        g_string_append(out, ctext);
        g_string_append_c(out, '\n');
        g_free(ctext);
    }
    g_free(cpath);

    char *css = g_strdup(BASE_CSS);
    char *fpath = g_build_filename(home, ".cache/desktop-studio/fonts.json", NULL);
    JsonParser *jp = json_parser_new();
    if (json_parser_load_from_file(jp, fpath, NULL)) {
        JsonObject *obj = json_node_get_object(json_parser_get_root(jp));
        if (obj) {
            if (json_object_has_member(obj, "ui")) {
                char *q = g_strdup_printf("\"%s\"", json_object_get_string_member(obj, "ui"));
                char *tmp = replace_all(css, "\"Inter\"", q);
                g_free(css); css = tmp; g_free(q);
            }
            if (json_object_has_member(obj, "bar")) {
                char *q = g_strdup_printf("\"%s\"", json_object_get_string_member(obj, "bar"));
                char *tmp = replace_all(css, "\"JetBrainsMono Nerd Font Propo\"", q);
                g_free(css); css = tmp; g_free(q);
            }
            if (json_object_has_member(obj, "icon")) {
                char *q = g_strdup_printf("\"%s\"", json_object_get_string_member(obj, "icon"));
                char *tmp = replace_all(css, "\"JetBrainsMono Nerd Font\"", q);
                g_free(css); css = tmp; g_free(q);
            }
        }
    }
    g_object_unref(jp);
    g_free(fpath);
    g_string_append(out, css);
    g_free(css);
    return g_string_free(out, FALSE);
}

static void launcher_quit(Launcher *l) {
    char *txt = NULL;
    if (g_file_get_contents(l->pidf, &txt, NULL, NULL)) {
        if (atoi(txt) == (int)getpid()) unlink(l->pidf);
        g_free(txt);
    }
    g_application_quit(G_APPLICATION(l->app));
}

static gboolean on_sigterm(gpointer data) {
    launcher_quit((Launcher *)data);
    return G_SOURCE_REMOVE;
}

static void load_conf(Launcher *l) {
    l->layout = g_strdup("fullscreen");
    l->icon_size = g_strdup("medium");
    l->view = g_strdup("grid");
    l->categories = TRUE;
    l->pinned = g_ptr_array_new_with_free_func(g_free);

    JsonParser *jp = json_parser_new();
    if (json_parser_load_from_file(jp, l->conf_path, NULL)) {
        JsonObject *o = json_node_get_object(json_parser_get_root(jp));
        if (o) {
            if (json_object_has_member(o, "layout")) {
                g_free(l->layout);
                l->layout = g_strdup(json_object_get_string_member(o, "layout"));
            }
            if (json_object_has_member(o, "icon_size")) {
                g_free(l->icon_size);
                l->icon_size = g_strdup(json_object_get_string_member(o, "icon_size"));
            }
            if (json_object_has_member(o, "view")) {
                g_free(l->view);
                l->view = g_strdup(json_object_get_string_member(o, "view"));
            }
            if (json_object_has_member(o, "categories")) {
                l->categories = json_object_get_boolean_member(o, "categories");
            }
            if (json_object_has_member(o, "pinned")) {
                JsonArray *arr = json_object_get_array_member(o, "pinned");
                for (guint i = 0; i < json_array_get_length(arr); i++) {
                    const char *s = json_array_get_string_element(arr, i);
                    if (s && *s) g_ptr_array_add(l->pinned, g_strdup(s));
                }
            }
        }
    }
    g_object_unref(jp);

    l->usage = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, NULL);
    JsonParser *up = json_parser_new();
    if (json_parser_load_from_file(up, l->usage_path, NULL)) {
        JsonNode *root = json_parser_get_root(up);
        if (root && JSON_NODE_HOLDS_OBJECT(root)) {
            JsonObject *o = json_node_get_object(root);
            GList *members = json_object_get_members(o);
            for (GList *it = members; it; it = it->next) {
                const char *k = it->data;
                gint64 v = json_object_get_int_member(o, k);
                g_hash_table_insert(l->usage, g_strdup(k), GINT_TO_POINTER((gint)v));
            }
            g_list_free(members);
        }
    }
    g_object_unref(up);
}

static void save_conf(Launcher *l) {
    char *dir = g_path_get_dirname(l->conf_path);
    g_mkdir_with_parents(dir, 0755);
    g_free(dir);
    JsonBuilder *b = json_builder_new();
    json_builder_begin_object(b);
    json_builder_set_member_name(b, "layout");    json_builder_add_string_value(b, l->layout);
    json_builder_set_member_name(b, "icon_size"); json_builder_add_string_value(b, l->icon_size);
    json_builder_set_member_name(b, "view");      json_builder_add_string_value(b, l->view);
    json_builder_set_member_name(b, "categories");json_builder_add_boolean_value(b, l->categories);
    json_builder_set_member_name(b, "pinned");
    json_builder_begin_array(b);
    for (guint i = 0; i < l->pinned->len; i++)
        json_builder_add_string_value(b, g_ptr_array_index(l->pinned, i));
    json_builder_end_array(b);
    json_builder_end_object(b);
    JsonGenerator *gen = json_generator_new();
    json_generator_set_pretty(gen, TRUE);
    json_generator_set_indent(gen, 1);
    JsonNode *root = json_builder_get_root(b);
    json_generator_set_root(gen, root);
    json_generator_to_file(gen, l->conf_path, NULL);
    json_node_free(root);
    g_object_unref(gen);
    g_object_unref(b);
}

static void save_usage(Launcher *l) {
    JsonBuilder *b = json_builder_new();
    json_builder_begin_object(b);
    GHashTableIter iter;
    gpointer k, v;
    g_hash_table_iter_init(&iter, l->usage);
    while (g_hash_table_iter_next(&iter, &k, &v)) {
        json_builder_set_member_name(b, (const char *)k);
        json_builder_add_int_value(b, GPOINTER_TO_INT(v));
    }
    json_builder_end_object(b);
    JsonGenerator *gen = json_generator_new();
    json_generator_set_pretty(gen, TRUE);
    json_generator_set_indent(gen, 1);
    JsonNode *root = json_builder_get_root(b);
    json_generator_set_root(gen, root);
    json_generator_to_file(gen, l->usage_path, NULL);
    json_node_free(root);
    g_object_unref(gen);
    g_object_unref(b);
}

static gboolean is_pinned(Launcher *l, const char *id) {
    for (guint i = 0; i < l->pinned->len; i++) {
        if (strcmp(g_ptr_array_index(l->pinned, i), id) == 0) return TRUE;
    }
    return FALSE;
}

static int pin_index(Launcher *l, const char *id) {
    for (guint i = 0; i < l->pinned->len; i++) {
        if (strcmp(g_ptr_array_index(l->pinned, i), id) == 0) return (int)i;
    }
    return 99999;
}

static int get_usage(Launcher *l, const char *id) {
    return GPOINTER_TO_INT(g_hash_table_lookup(l->usage, id));
}

static char *categorize_app(GAppInfo *a) {
    const char *raw = NULL;
    if (G_IS_DESKTOP_APP_INFO(a)) raw = g_desktop_app_info_get_categories(G_DESKTOP_APP_INFO(a));
    if (!raw || !*raw) return g_strdup("other");
    char **parts = g_strsplit(raw, ";", -1);
    for (size_t i = 0; i < sizeof(PRIORITY_IDX) / sizeof(PRIORITY_IDX[0]); i++) {
        const CatSpec *cs = &CATS[PRIORITY_IDX[i]];
        for (int j = 0; parts[j]; j++) {
            if (!*parts[j]) continue;
            char *needle = g_strdup_printf(";%s;", parts[j]);
            gboolean match = strstr(cs->cats, needle) != NULL;
            g_free(needle);
            if (match) { g_strfreev(parts); return g_strdup(cs->key); }
        }
    }
    g_strfreev(parts);
    return g_strdup("other");
}

static int cmp_entry_name(const void *a, const void *b) {
    const AppEntry *ea = *(const AppEntry *const *)a;
    const AppEntry *eb = *(const AppEntry *const *)b;
    return strcmp(ea->name_lc, eb->name_lc);
}

static void load_apps(Launcher *l) {
    l->apps = g_ptr_array_new_with_free_func(app_entry_free);
    GList *all = g_app_info_get_all();
    for (GList *it = all; it; it = it->next) {
        GAppInfo *a = it->data;
        const char *id = g_app_info_get_id(a);
        if (!g_app_info_should_show(a) || !id || !*id) continue;
        AppEntry *e = g_new0(AppEntry, 1);
        e->info = g_object_ref(a);
        e->id = g_strdup(id);
        const char *nm = g_app_info_get_display_name(a);
        e->name = g_strdup(nm ? nm : id);
        e->name_lc = g_utf8_strdown(e->name, -1);
        const char *desc = g_app_info_get_description(a);
        e->desc = g_strdup(desc ? desc : "");
        const char *exec = g_app_info_get_executable(a);
        GString *hay = g_string_new(e->name_lc);
        g_string_append_c(hay, ' ');
        char *dl = g_utf8_strdown(e->desc, -1);
        g_string_append(hay, dl); g_free(dl);
        if (exec && *exec) {
            char *el = g_utf8_strdown(exec, -1);
            g_string_append_c(hay, ' ');
            g_string_append(hay, el);
            g_free(el);
        }
        if (G_IS_DESKTOP_APP_INFO(a)) {
            const char *const *kws = g_desktop_app_info_get_keywords(G_DESKTOP_APP_INFO(a));
            if (kws) {
                for (int i = 0; kws[i]; i++) {
                    char *kl = g_utf8_strdown(kws[i], -1);
                    g_string_append_c(hay, ' ');
                    g_string_append(hay, kl);
                    g_free(kl);
                }
            }
        }
        e->hay_lc = g_string_free(hay, FALSE);
        e->cat = categorize_app(a);
        g_ptr_array_add(l->apps, e);
    }
    g_list_free_full(all, g_object_unref);
    g_ptr_array_sort(l->apps, cmp_entry_name);
}

static int icon_px(const char *s) {
    if (strcmp(s, "small") == 0) return 40;
    if (strcmp(s, "large") == 0) return 76;
    return 56;
}

static void refresh(Launcher *l);
static void build_categories(Launcher *l);
static void build_window(Launcher *l);

static void clear_box(GtkWidget *box) {
    GtkWidget *ch;
    while ((ch = gtk_widget_get_first_child(box)) != NULL) {
        if (GTK_IS_BOX(box)) gtk_box_remove(GTK_BOX(box), ch);
        else gtk_widget_unparent(ch);
    }
}

static void mark_cat(Launcher *l) {
    GHashTableIter iter;
    gpointer k, v;
    g_hash_table_iter_init(&iter, l->catbtns);
    while (g_hash_table_iter_next(&iter, &k, &v)) {
        GtkWidget *b = v;
        if (strcmp((const char *)k, l->cat) == 0) gtk_widget_add_css_class(b, "on");
        else gtk_widget_remove_css_class(b, "on");
    }
}

static void on_cat_click(GtkButton *btn, gpointer data) {
    const char *key = data;
    g_free(G->cat);
    G->cat = g_strdup(key);
    gtk_editable_set_text(GTK_EDITABLE(G->search), "");
    mark_cat(G);
    refresh(G);
    gtk_widget_grab_focus(G->search);
}

static void build_categories(Launcher *l) {
    int counts[NUM_CATS];
    memset(counts, 0, sizeof(counts));
    for (guint i = 0; i < l->apps->len; i++) {
        AppEntry *e = g_ptr_array_index(l->apps, i);
        counts[0]++;
        if (is_pinned(l, e->id)) counts[1]++;
        if (get_usage(l, e->id) > 0) counts[2]++;
        for (int c = 3; c < NUM_CATS; c++) {
            if (strcmp(e->cat, CATS[c].key) == 0) { counts[c]++; break; }
        }
    }
    if (counts[2] > 12) counts[2] = 12;
    g_hash_table_remove_all(l->catbtns);
    if (l->side) clear_box(l->side);
    if (l->chips) clear_box(l->chips);

    for (int i = 0; i < NUM_CATS; i++) {
        if (counts[i] == 0 && strcmp(CATS[i].key, "all") != 0) continue;
        GtkWidget *b = NULL;
        if (l->side) {
            b = gtk_button_new();
            gtk_widget_add_css_class(b, "catbtn");
            GtkWidget *row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 10);
            char *gs = unichar_str(CATS[i].glyph);
            GtkWidget *g = gtk_label_new(gs);
            g_free(gs);
            gtk_widget_add_css_class(g, "catglyph");
            gtk_box_append(GTK_BOX(row), g);
            GtkWidget *nl = gtk_label_new(CATS[i].label);
            gtk_label_set_xalign(GTK_LABEL(nl), 0);
            gtk_widget_set_hexpand(nl, TRUE);
            gtk_box_append(GTK_BOX(row), nl);
            char cbuf[16];
            snprintf(cbuf, sizeof(cbuf), "%d", counts[i]);
            GtkWidget *cl = gtk_label_new(cbuf);
            gtk_widget_add_css_class(cl, "count");
            gtk_box_append(GTK_BOX(row), cl);
            gtk_button_set_child(GTK_BUTTON(b), row);
            gtk_widget_set_size_request(b, 210, -1);
            gtk_box_append(GTK_BOX(l->side), b);
        } else if (l->chips) {
            b = gtk_button_new_with_label(CATS[i].label);
            gtk_widget_add_css_class(b, "chip");
            gtk_box_append(GTK_BOX(l->chips), b);
        } else {
            continue;
        }
        g_signal_connect(b, "clicked", G_CALLBACK(on_cat_click), (gpointer)CATS[i].key);
        g_hash_table_insert(l->catbtns, g_strdup(CATS[i].key), b);
    }
    mark_cat(l);
}

typedef struct {
    AppEntry *e;
    int       rank;
    int       usage;
} ScoredApp;

static int cmp_scored(const void *a, const void *b) {
    const ScoredApp *sa = a, *sb = b;
    if (sa->rank != sb->rank) return sa->rank - sb->rank;
    if (sa->usage != sb->usage) return sb->usage - sa->usage;
    return strcmp(sa->e->name_lc, sb->e->name_lc);
}

static void launch_app(Launcher *l, AppEntry *e) {
    int u = get_usage(l, e->id) + 1;
    g_hash_table_insert(l->usage, g_strdup(e->id), GINT_TO_POINTER(u));
    save_usage(l);
    char *argv[] = {"uwsm", "app", "-s", "app.slice", "--", e->id, NULL};
    g_spawn_async(NULL, argv, NULL,
                  G_SPAWN_SEARCH_PATH | G_SPAWN_STDOUT_TO_DEV_NULL | G_SPAWN_STDERR_TO_DEV_NULL,
                  NULL, NULL, NULL, NULL);
    launcher_quit(l);
}

static void on_tile_click(GtkButton *btn, gpointer data) {
    launch_app(G, (AppEntry *)data);
}

static void on_tile_right_click(GtkGestureClick *g, int n_press, double x, double y, gpointer data) {
    AppEntry *e = data;
    int idx = -1;
    for (guint i = 0; i < G->pinned->len; i++) {
        if (strcmp(g_ptr_array_index(G->pinned, i), e->id) == 0) { idx = (int)i; break; }
    }
    if (idx >= 0) g_ptr_array_remove_index(G->pinned, (guint)idx);
    else g_ptr_array_add(G->pinned, g_strdup(e->id));
    save_conf(G);
    build_categories(G);
    refresh(G);
}

static void load_icon_cache(Launcher *l) {
    l->icon_cache = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, g_free);
    l->icon_cache_path = g_build_filename(l->home, ".cache/desktop-studio/launcher-icon-cache.tsv", NULL);
    char *txt = NULL;
    if (!g_file_get_contents(l->icon_cache_path, &txt, NULL, NULL) || !txt) return;
    char **lines = g_strsplit(txt, "\n", -1);
    g_free(txt);
    for (int i = 0; lines[i]; i++) {
        char *tab = strchr(lines[i], '\t');
        if (!tab) continue;
        *tab = '\0';
        const char *k = lines[i], *v = tab + 1;
        if (*k && (!*v || g_file_test(v, G_FILE_TEST_EXISTS))) {
            g_hash_table_insert(l->icon_cache, g_strdup(k), g_strdup(v));
        }
    }
    g_strfreev(lines);
}

static void save_icon_cache(Launcher *l) {
    if (!l->icon_cache_dirty) return;
    char *dir = g_path_get_dirname(l->icon_cache_path);
    g_mkdir_with_parents(dir, 0755); g_free(dir);
    GString *out = g_string_new(NULL);
    GHashTableIter it; gpointer k, v;
    g_hash_table_iter_init(&it, l->icon_cache);
    while (g_hash_table_iter_next(&it, &k, &v)) {
        g_string_append_printf(out, "%s\t%s\n", (const char *)k, (const char *)v);
    }
    g_file_set_contents(l->icon_cache_path, out->str, out->len, NULL);
    g_string_free(out, TRUE);
    l->icon_cache_dirty = FALSE;
}

static char *cache_icon_png(Launcher *l, const char *src_path, const char *ikey) {
    if (!src_path || !*src_path) return NULL;
    char *dir = g_build_filename(l->home, ".cache/desktop-studio/launcher-icons", NULL);
    g_mkdir_with_parents(dir, 0755);
    char *md5 = g_compute_checksum_for_string(G_CHECKSUM_MD5, ikey, -1);
    char *dst = g_strdup_printf("%s/%s.png", dir, md5);
    g_free(md5); g_free(dir);
    if (!g_file_test(dst, G_FILE_TEST_EXISTS)) {
        GdkPixbuf *pb = gdk_pixbuf_new_from_file_at_scale(src_path, 96, 96, TRUE, NULL);
        if (pb) {
            gdk_pixbuf_save(pb, dst, "png", NULL, NULL);
            g_object_unref(pb);
        } else {
            g_free(dst);
            return g_strdup(src_path);
        }
    }
    return dst;
}

static char *resolve_icon_path(Launcher *l, GIcon *icon, int size) {
    if (!icon) return NULL;
    if (G_IS_FILE_ICON(icon)) {
        GFile *f = g_file_icon_get_file(G_FILE_ICON(icon));
        if (!f) return NULL;
        char *p = g_file_get_path(f);
        if (!p) return NULL;
        char *ikey = g_strdup_printf("file:%s", p);
        const char *cached = g_hash_table_lookup(l->icon_cache, ikey);
        if (cached && *cached) { g_free(p); g_free(ikey); return g_strdup(cached); }
        char *png = g_str_has_suffix(p, ".svg") ? cache_icon_png(l, p, ikey) : g_strdup(p);
        g_hash_table_insert(l->icon_cache, ikey, g_strdup(png ? png : ""));
        l->icon_cache_dirty = TRUE;
        g_free(p);
        return png;
    }
    char *ikey = g_icon_to_string(icon);
    if (!ikey) return NULL;
    const char *cached = g_hash_table_lookup(l->icon_cache, ikey);
    if (cached != NULL) {
        /* Upgrade legacy .svg cache entries to pre-rasterized 96px PNG */
        if (*cached && g_str_has_suffix(cached, ".svg")) {
            char *png = cache_icon_png(l, cached, ikey);
            g_hash_table_insert(l->icon_cache, ikey, g_strdup(png ? png : ""));
            l->icon_cache_dirty = TRUE;
            return png;
        }
        g_free(ikey);
        return *cached ? g_strdup(cached) : NULL;
    }
    /* Cache miss: only now query GtkIconTheme (slow first time on Papirus-Dark) */
    if (!l->theme_lazy) l->theme_lazy = gtk_icon_theme_get_for_display(gdk_display_get_default());
    char *found = NULL;
    GtkIconPaintable *p = gtk_icon_theme_lookup_by_gicon(l->theme_lazy, icon, 96, 1, GTK_TEXT_DIR_LTR, 0);
    if (p) {
        GFile *f = gtk_icon_paintable_get_file(p);
        if (f) { found = g_file_get_path(f); g_object_unref(f); }
        g_object_unref(p);
    }
    char *final_p = (found && g_str_has_suffix(found, ".svg")) ? cache_icon_png(l, found, ikey) : g_strdup(found ? found : "");
    g_free(found);
    g_hash_table_insert(l->icon_cache, ikey, g_strdup(final_p ? final_p : ""));
    l->icon_cache_dirty = TRUE;
    return (final_p && *final_p) ? final_p : (g_free(final_p), NULL);
}

static GtkWidget *make_tile(Launcher *l, AppEntry *e, int size, gboolean horiz) {
    GtkWidget *b = gtk_button_new();
    gtk_widget_add_css_class(b, "app");
    GtkWidget *box = gtk_box_new(horiz ? GTK_ORIENTATION_HORIZONTAL : GTK_ORIENTATION_VERTICAL, horiz ? 14 : 8);
    if (!horiz) gtk_widget_set_size_request(b, size + 70, -1);

    GIcon *icon = g_app_info_get_icon(e->info);
    char *ipath = resolve_icon_path(l, icon, size);
    GtkWidget *img;
    if (ipath) {
        img = gtk_image_new_from_file(ipath);
        g_free(ipath);
    } else {
        img = gtk_image_new();
    }
    gtk_image_set_pixel_size(GTK_IMAGE(img), size);
    gtk_box_append(GTK_BOX(box), img);

    char *disp = is_pinned(l, e->id) ? g_strdup_printf("★ %s", e->name) : g_strdup(e->name);
    if (horiz) {
        GtkWidget *txt = gtk_box_new(GTK_ORIENTATION_VERTICAL, 0);
        gtk_widget_set_valign(txt, GTK_ALIGN_CENTER);
        GtkWidget *nl = gtk_label_new(disp);
        gtk_label_set_xalign(GTK_LABEL(nl), 0);
        gtk_widget_add_css_class(nl, "appname");
        gtk_box_append(GTK_BOX(txt), nl);
        GtkWidget *dl = gtk_label_new(e->desc);
        gtk_label_set_xalign(GTK_LABEL(dl), 0);
        gtk_label_set_ellipsize(GTK_LABEL(dl), PANGO_ELLIPSIZE_END);
        gtk_label_set_max_width_chars(GTK_LABEL(dl), 60);
        gtk_widget_add_css_class(dl, "appdesc");
        gtk_box_append(GTK_BOX(txt), dl);
        gtk_box_append(GTK_BOX(box), txt);
    } else {
        GtkWidget *nl = gtk_label_new(disp);
        gtk_label_set_ellipsize(GTK_LABEL(nl), PANGO_ELLIPSIZE_END);
        gtk_label_set_max_width_chars(GTK_LABEL(nl), 14);
        gtk_label_set_justify(GTK_LABEL(nl), GTK_JUSTIFY_CENTER);
        gtk_widget_add_css_class(nl, "appname");
        gtk_box_append(GTK_BOX(box), nl);
    }
    g_free(disp);
    gtk_button_set_child(GTK_BUTTON(b), box);
    gtk_widget_set_tooltip_text(b, *e->desc ? e->desc : e->name);
    g_signal_connect(b, "clicked", G_CALLBACK(on_tile_click), e);
    GtkGesture *rc = gtk_gesture_click_new();
    gtk_gesture_single_set_button(GTK_GESTURE_SINGLE(rc), 3);
    g_signal_connect(rc, "released", G_CALLBACK(on_tile_right_click), e);
    gtk_widget_add_controller(b, GTK_EVENT_CONTROLLER(rc));
    return b;
}

static void refresh(Launcher *l) {
    const char *raw_q = gtk_editable_get_text(GTK_EDITABLE(l->search));
    char *q = g_strstrip(g_utf8_strdown(raw_q ? raw_q : "", -1));
    GArray *vis = g_array_new(FALSE, FALSE, sizeof(ScoredApp));

    if (*q) {
        char **words = g_strsplit(q, " ", -1);
        for (guint i = 0; i < l->apps->len; i++) {
            AppEntry *e = g_ptr_array_index(l->apps, i);
            gboolean ok = TRUE;
            for (int w = 0; words[w]; w++) {
                if (*words[w] && !strstr(e->hay_lc, words[w])) { ok = FALSE; break; }
            }
            if (!ok) continue;
            ScoredApp sa;
            sa.e = e;
            sa.rank = g_str_has_prefix(e->name_lc, q) ? 0 : (strstr(e->name_lc, q) ? 1 : 2);
            sa.usage = get_usage(l, e->id);
            g_array_append_val(vis, sa);
        }
        g_strfreev(words);
        g_array_sort(vis, cmp_scored);
    } else if (strcmp(l->cat, "all") == 0) {
        for (guint i = 0; i < l->apps->len; i++) {
            ScoredApp sa = {g_ptr_array_index(l->apps, i), 0, 0};
            g_array_append_val(vis, sa);
        }
    } else if (strcmp(l->cat, "pinned") == 0) {
        for (guint i = 0; i < l->apps->len; i++) {
            AppEntry *e = g_ptr_array_index(l->apps, i);
            if (!is_pinned(l, e->id)) continue;
            ScoredApp sa = {e, pin_index(l, e->id), 0};
            g_array_append_val(vis, sa);
        }
        g_array_sort(vis, cmp_scored);
    } else if (strcmp(l->cat, "frequent") == 0) {
        for (guint i = 0; i < l->apps->len; i++) {
            AppEntry *e = g_ptr_array_index(l->apps, i);
            int u = get_usage(l, e->id);
            if (u <= 0) continue;
            ScoredApp sa = {e, 0, u};
            g_array_append_val(vis, sa);
        }
        g_array_sort(vis, cmp_scored);
        if (vis->len > 12) g_array_set_size(vis, 12);
    } else {
        for (guint i = 0; i < l->apps->len; i++) {
            AppEntry *e = g_ptr_array_index(l->apps, i);
            if (strcmp(e->cat, l->cat) != 0) continue;
            ScoredApp sa = {e, 0, 0};
            g_array_append_val(vis, sa);
        }
    }

    if (*q) {
        char *t = g_strdup_printf("Results for “%s”", raw_q);
        gtk_label_set_text(GTK_LABEL(l->title), t);
        g_free(t);
    } else {
        const char *lbl = "All apps";
        for (int i = 0; i < NUM_CATS; i++) if (strcmp(CATS[i].key, l->cat) == 0) lbl = CATS[i].label;
        gtk_label_set_text(GTK_LABEL(l->title), lbl);
    }
    char *sub = g_strdup_printf("%u app%s%s", vis->len, vis->len == 1 ? "" : "s",
                                vis->len > 21 ? "  ·  scroll for more ↓" : "");
    gtk_label_set_text(GTK_LABEL(l->subtitle), sub);
    g_free(sub);

    if (vis->len == 0) {
        const char *msg = (!*q && strcmp(l->cat, "pinned") == 0) ? "Right-click any app to pin it here."
                        : (!*q && strcmp(l->cat, "frequent") == 0) ? "Apps you open will show up here."
                        : "No apps found.";
        GtkWidget *e = gtk_label_new(msg);
        gtk_widget_set_vexpand(e, TRUE);
        gtk_widget_add_css_class(e, "empty");
        gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(l->scroller), e);
        l->first = NULL;
    } else {
        int size = icon_px(l->icon_size);
        gboolean horiz = strcmp(l->view, "list") == 0;
        GtkWidget *container;
        if (horiz) {
            container = gtk_list_box_new();
            gtk_list_box_set_selection_mode(GTK_LIST_BOX(container), GTK_SELECTION_NONE);
            gtk_widget_add_css_class(container, "applist");
            for (guint i = 0; i < vis->len; i++) {
                AppEntry *e = g_array_index(vis, ScoredApp, i).e;
                gtk_list_box_append(GTK_LIST_BOX(container), make_tile(l, e, size, TRUE));
            }
        } else {
            container = gtk_flow_box_new();
            gtk_widget_set_valign(container, GTK_ALIGN_START);
            gtk_flow_box_set_selection_mode(GTK_FLOW_BOX(container), GTK_SELECTION_NONE);
            gtk_flow_box_set_homogeneous(GTK_FLOW_BOX(container), TRUE);
            gtk_flow_box_set_min_children_per_line(GTK_FLOW_BOX(container), 3);
            gtk_flow_box_set_max_children_per_line(GTK_FLOW_BOX(container), 10);
            gtk_flow_box_set_row_spacing(GTK_FLOW_BOX(container), 6);
            gtk_flow_box_set_column_spacing(GTK_FLOW_BOX(container), 6);
            for (guint i = 0; i < vis->len; i++) {
                AppEntry *e = g_array_index(vis, ScoredApp, i).e;
                gtk_flow_box_append(GTK_FLOW_BOX(container), make_tile(l, e, size, FALSE));
            }
        }
        gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(l->scroller), container);
        l->first = g_array_index(vis, ScoredApp, 0).e;
    }
    g_array_free(vis, TRUE);
    g_free(q);
}

static void on_opt_toggle(GtkCheckButton *cb, gpointer data) {
    if (G->suppress_opts || !gtk_check_button_get_active(cb)) return;
    const char *key = g_object_get_data(G_OBJECT(cb), "opt-key");
    const char *val = data;
    if (strcmp(key, "layout") == 0) { g_free(G->layout); G->layout = g_strdup(val); }
    else if (strcmp(key, "icon_size") == 0) { g_free(G->icon_size); G->icon_size = g_strdup(val); }
    else if (strcmp(key, "view") == 0) { g_free(G->view); G->view = g_strdup(val); }
    save_conf(G);
    if (strcmp(key, "layout") == 0) {
        GtkWidget *old = G->win;
        build_window(G);
        gtk_window_destroy(GTK_WINDOW(old));
    } else {
        refresh(G);
    }
}

static void on_opt_cats(GtkCheckButton *cb, gpointer data) {
    if (G->suppress_opts) return;
    G->categories = gtk_check_button_get_active(cb);
    save_conf(G);
    GtkWidget *old = G->win;
    build_window(G);
    gtk_window_destroy(GTK_WINDOW(old));
}

static void add_opt_group(GtkWidget *box, const char *title, const char *key, const char *cur,
                          const char *const vals[], const char *const labels[], int n) {
    GtkWidget *t = gtk_label_new(title);
    gtk_label_set_xalign(GTK_LABEL(t), 0);
    gtk_widget_add_css_class(t, "opt-title");
    gtk_box_append(GTK_BOX(box), t);
    GtkWidget *first = NULL;
    for (int i = 0; i < n; i++) {
        GtkWidget *cb = gtk_check_button_new_with_label(labels[i]);
        gtk_check_button_set_active(GTK_CHECK_BUTTON(cb), strcmp(cur, vals[i]) == 0);
        if (first) gtk_check_button_set_group(GTK_CHECK_BUTTON(cb), GTK_CHECK_BUTTON(first));
        else first = cb;
        g_object_set_data(G_OBJECT(cb), "opt-key", (gpointer)key);
        g_signal_connect(cb, "toggled", G_CALLBACK(on_opt_toggle), (gpointer)vals[i]);
        gtk_box_append(GTK_BOX(box), cb);
    }
}

static GtkWidget *make_options_popover(Launcher *l) {
    GtkWidget *pop = gtk_popover_new();
    GtkWidget *box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 4);
    gtk_widget_set_margin_start(box, 10); gtk_widget_set_margin_end(box, 10);
    gtk_widget_set_margin_top(box, 8);    gtk_widget_set_margin_bottom(box, 10);
    l->suppress_opts = TRUE;
    static const char *lv[] = {"fullscreen", "centered", "drawer"};
    static const char *ll[] = {"Full screen (launchpad)", "Centered window", "Side drawer"};
    add_opt_group(box, "Layout", "layout", l->layout, lv, ll, 3);
    static const char *sv[] = {"small", "medium", "large"};
    static const char *sl[] = {"Small", "Medium", "Large"};
    add_opt_group(box, "Icon size", "icon_size", l->icon_size, sv, sl, 3);
    static const char *vv[] = {"grid", "list"};
    static const char *vl[] = {"Grid", "List with descriptions"};
    add_opt_group(box, "View", "view", l->view, vv, vl, 2);
    GtkWidget *t = gtk_label_new("Sidebar");
    gtk_label_set_xalign(GTK_LABEL(t), 0);
    gtk_widget_add_css_class(t, "opt-title");
    gtk_box_append(GTK_BOX(box), t);
    GtkWidget *cb = gtk_check_button_new_with_label("Show categories");
    gtk_check_button_set_active(GTK_CHECK_BUTTON(cb), l->categories);
    g_signal_connect(cb, "toggled", G_CALLBACK(on_opt_cats), NULL);
    gtk_box_append(GTK_BOX(box), cb);
    GtkWidget *hint = gtk_label_new("Right-click an app to pin it");
    gtk_label_set_xalign(GTK_LABEL(hint), 0);
    gtk_widget_set_margin_top(hint, 6);
    gtk_widget_add_css_class(hint, "sub");
    gtk_box_append(GTK_BOX(box), hint);
    l->suppress_opts = FALSE;
    gtk_popover_set_child(GTK_POPOVER(pop), box);
    return pop;
}

static gboolean on_key(GtkEventControllerKey *c, guint kv, guint kc, GdkModifierType st, gpointer data) {
    Launcher *l = data;
    if (kv == GDK_KEY_Escape) {
        const char *txt = gtk_editable_get_text(GTK_EDITABLE(l->search));
        if (txt && *txt) gtk_editable_set_text(GTK_EDITABLE(l->search), "");
        else launcher_quit(l);
        return TRUE;
    }
    return FALSE;
}

static GtkWidget *make_options_popover(Launcher *l);
static void on_opts_click(GtkButton *b, gpointer data) {
    Launcher *l = data;
    GtkWidget *pop = g_object_get_data(G_OBJECT(b), "pop");
    if (!pop) {
        pop = make_options_popover(l);
        gtk_widget_set_parent(pop, GTK_WIDGET(b));
        g_object_set_data(G_OBJECT(b), "pop", pop);
    }
    gtk_popover_popup(GTK_POPOVER(pop));
}

static void on_search_changed(GtkEditable *e, gpointer data) { refresh((Launcher *)data); }
static void on_search_activate(GtkEntry *e, gpointer data) {
    Launcher *l = data;
    if (l->first) launch_app(l, l->first);
}
static void on_backdrop_click(GtkGestureClick *g, int n, double x, double y, gpointer data) { launcher_quit((Launcher *)data); }

static void build_window(Launcher *l) {
    GtkWidget *win = gtk_application_window_new(l->app);
    gtk_widget_add_css_class(win, "launcher");
    gtk_layer_init_for_window(GTK_WINDOW(win));
    gtk_layer_set_namespace(GTK_WINDOW(win), "desktop-launcher");
    gtk_layer_set_layer(GTK_WINDOW(win), GTK_LAYER_SHELL_LAYER_OVERLAY);
    gtk_layer_set_keyboard_mode(GTK_WINDOW(win), GTK_LAYER_SHELL_KEYBOARD_MODE_EXCLUSIVE);
    gtk_layer_set_exclusive_zone(GTK_WINDOW(win), -1);
    gtk_layer_set_anchor(GTK_WINDOW(win), GTK_LAYER_SHELL_EDGE_TOP, TRUE);
    gtk_layer_set_anchor(GTK_WINDOW(win), GTK_LAYER_SHELL_EDGE_BOTTOM, TRUE);
    gtk_layer_set_anchor(GTK_WINDOW(win), GTK_LAYER_SHELL_EDGE_LEFT, TRUE);
    gtk_layer_set_anchor(GTK_WINDOW(win), GTK_LAYER_SHELL_EDGE_RIGHT, TRUE);
    l->win = win;

    GtkWidget *overlay = gtk_overlay_new();
    GtkWidget *backdrop = gtk_box_new(GTK_ORIENTATION_VERTICAL, 0);
    gtk_widget_set_hexpand(backdrop, TRUE);
    gtk_widget_set_vexpand(backdrop, TRUE);
    gtk_widget_add_css_class(backdrop, "backdrop");
    gboolean is_fs = strcmp(l->layout, "fullscreen") == 0;
    gboolean is_center = strcmp(l->layout, "centered") == 0;
    if (is_fs) gtk_widget_add_css_class(backdrop, "solid");
    GtkGesture *bc = gtk_gesture_click_new();
    g_signal_connect(bc, "released", G_CALLBACK(on_backdrop_click), l);
    gtk_widget_add_controller(backdrop, GTK_EVENT_CONTROLLER(bc));
    gtk_overlay_set_child(GTK_OVERLAY(overlay), backdrop);

    GtkWidget *sheet = gtk_box_new(GTK_ORIENTATION_VERTICAL, 14);
    gtk_widget_add_css_class(sheet, "sheet");
    gtk_widget_add_controller(sheet, GTK_EVENT_CONTROLLER(gtk_gesture_click_new()));
    if (is_fs) {
        gtk_widget_add_css_class(sheet, "fullscreen");
        gtk_widget_set_hexpand(sheet, TRUE);
        gtk_widget_set_vexpand(sheet, TRUE);
        gtk_widget_set_margin_top(sheet, 30);
    } else if (is_center) {
        gtk_widget_set_halign(sheet, GTK_ALIGN_CENTER);
        gtk_widget_set_valign(sheet, GTK_ALIGN_CENTER);
        gtk_widget_set_size_request(sheet, 980, 660);
    } else {
        gtk_widget_set_halign(sheet, GTK_ALIGN_START);
        gtk_widget_set_valign(sheet, GTK_ALIGN_FILL);
        gtk_widget_set_size_request(sheet, 470, -1);
        gtk_widget_set_margin_top(sheet, 10);
        gtk_widget_set_margin_bottom(sheet, 10);
        gtk_widget_set_margin_start(sheet, 10);
    }
    gtk_overlay_add_overlay(GTK_OVERLAY(overlay), sheet);
    gtk_window_set_child(GTK_WINDOW(win), overlay);

    GtkWidget *top = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 10);
    if (is_fs) {
        gtk_widget_set_halign(top, GTK_ALIGN_CENTER);
        gtk_widget_set_size_request(top, 640, -1);
    }
    GtkWidget *sbox = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 10);
    gtk_widget_set_hexpand(sbox, TRUE);
    gtk_widget_add_css_class(sbox, "search");
    char *sg = unichar_str(0xF0349);
    GtkWidget *sicon = gtk_label_new(sg); g_free(sg);
    gtk_widget_add_css_class(sicon, "search-glyph");
    gtk_box_append(GTK_BOX(sbox), sicon);
    l->search = gtk_entry_new();
    gtk_entry_set_placeholder_text(GTK_ENTRY(l->search), "Search apps…  (just start typing)");
    gtk_widget_set_hexpand(l->search, TRUE);
    g_signal_connect(l->search, "changed", G_CALLBACK(on_search_changed), l);
    g_signal_connect(l->search, "activate", G_CALLBACK(on_search_activate), l);
    gtk_box_append(GTK_BOX(sbox), l->search);
    gtk_box_append(GTK_BOX(top), sbox);

    GtkWidget *opts = gtk_button_new();
    char *og = unichar_str(0xF0493);
    gtk_button_set_label(GTK_BUTTON(opts), og); g_free(og);
    gtk_widget_add_css_class(opts, "opts-btn");
    gtk_widget_set_tooltip_text(opts, "App grid options");
    gtk_widget_set_valign(opts, GTK_ALIGN_CENTER);
    g_signal_connect(opts, "clicked", G_CALLBACK(on_opts_click), l);
    gtk_box_append(GTK_BOX(top), opts);
    gtk_box_append(GTK_BOX(sheet), top);

    GtkWidget *body = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 16);
    gtk_widget_set_vexpand(body, TRUE);
    l->side = NULL;
    l->chips = NULL;
    if (l->categories && !is_fs && !is_center) {
        GtkWidget *csc = gtk_scrolled_window_new();
        gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(csc), GTK_POLICY_AUTOMATIC, GTK_POLICY_NEVER);
        l->chips = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6);
        gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(csc), l->chips);
        gtk_box_append(GTK_BOX(sheet), csc);
    } else if (l->categories) {
        l->side = gtk_box_new(GTK_ORIENTATION_VERTICAL, 2);
        gtk_widget_set_valign(l->side, GTK_ALIGN_START);
        gtk_widget_add_css_class(l->side, "side");
        GtkWidget *ssc = gtk_scrolled_window_new();
        gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(ssc), GTK_POLICY_NEVER, GTK_POLICY_AUTOMATIC);
        gtk_scrolled_window_set_min_content_width(GTK_SCROLLED_WINDOW(ssc), 230);
        gtk_scrolled_window_set_max_content_width(GTK_SCROLLED_WINDOW(ssc), 240);
        gtk_scrolled_window_set_propagate_natural_width(GTK_SCROLLED_WINDOW(ssc), TRUE);
        gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(ssc), l->side);
        gtk_box_append(GTK_BOX(body), ssc);
    }

    GtkWidget *right = gtk_box_new(GTK_ORIENTATION_VERTICAL, 8);
    gtk_widget_set_hexpand(right, TRUE);
    GtkWidget *head = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 10);
    l->title = gtk_label_new("");
    gtk_label_set_xalign(GTK_LABEL(l->title), 0);
    gtk_widget_add_css_class(l->title, "heading");
    gtk_box_append(GTK_BOX(head), l->title);
    l->subtitle = gtk_label_new("");
    gtk_label_set_xalign(GTK_LABEL(l->subtitle), 0);
    gtk_widget_set_valign(l->subtitle, GTK_ALIGN_END);
    gtk_widget_set_hexpand(l->subtitle, TRUE);
    gtk_widget_add_css_class(l->subtitle, "sub");
    gtk_box_append(GTK_BOX(head), l->subtitle);
    gtk_box_append(GTK_BOX(right), head);

    l->scroller = gtk_scrolled_window_new();
    gtk_widget_set_vexpand(l->scroller, TRUE);
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(l->scroller), GTK_POLICY_NEVER, GTK_POLICY_AUTOMATIC);
    gtk_scrolled_window_set_overlay_scrolling(GTK_SCROLLED_WINDOW(l->scroller), FALSE);
    gtk_box_append(GTK_BOX(right), l->scroller);
    gtk_box_append(GTK_BOX(body), right);
    gtk_box_append(GTK_BOX(sheet), body);

    GtkEventController *kc = gtk_event_controller_key_new();
    gtk_event_controller_set_propagation_phase(kc, GTK_PHASE_CAPTURE);
    g_signal_connect(kc, "key-pressed", G_CALLBACK(on_key), l);
    gtk_widget_add_controller(win, kc);

    build_categories(l);
    refresh(l);
    save_icon_cache(l);
    gtk_window_present(GTK_WINDOW(win));
    gtk_widget_grab_focus(l->search);
}

static void on_activate(GtkApplication *app, gpointer data) {
    Launcher *l = data;
    l->app = app;
    char *css = build_css(l->home);
    GtkCssProvider *prov = gtk_css_provider_new();
    gtk_css_provider_load_from_string(prov, css);
    gtk_style_context_add_provider_for_display(gdk_display_get_default(),
                                               GTK_STYLE_PROVIDER(prov),
                                               GTK_STYLE_PROVIDER_PRIORITY_APPLICATION);
    g_object_unref(prov);
    g_free(css);
    build_window(l);
}

int main(int argc, char **argv) {
    unsetenv("LD_PRELOAD");
    const char *rt = g_getenv("XDG_RUNTIME_DIR");
    if (!rt || !*rt) rt = "/tmp";
    char *run = g_build_filename(rt, "desktop-panels", NULL);
    g_mkdir_with_parents(run, 0755);
    char *pidf = g_build_filename(run, "launcher.pid", NULL);
    g_free(run);

    /* Toggle if already running */
    char *old = NULL;
    if (g_file_get_contents(pidf, &old, NULL, NULL)) {
        int pid = atoi(old);
        g_free(old);
        if (pid > 0 && kill(pid, SIGTERM) == 0) {
            unlink(pidf);
            g_free(pidf);
            return 0;
        }
    }
    char pbuf[32];
    snprintf(pbuf, sizeof(pbuf), "%d", (int)getpid());
    g_file_set_contents(pidf, pbuf, -1, NULL);

    Launcher l;
    memset(&l, 0, sizeof(l));
    G = &l;
    l.pidf = pidf;
    l.home = g_strdup(g_get_home_dir());
    l.conf_path = g_build_filename(l.home, ".config/desktop-studio/launcher.json", NULL);
    l.usage_path = g_build_filename(l.home, ".local/share/desktop-studio/launcher-usage.json", NULL);
    l.cat = g_strdup("all");
    l.catbtns = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, NULL);
    load_conf(&l);
    load_icon_cache(&l);
    load_apps(&l);

    GtkApplication *app = gtk_application_new(NULL, G_APPLICATION_DEFAULT_FLAGS);
    g_signal_connect(app, "activate", G_CALLBACK(on_activate), &l);
    g_unix_signal_add(SIGTERM, on_sigterm, &l);
    int rc = g_application_run(G_APPLICATION(app), 0, NULL);

    char *chk = NULL;
    if (g_file_get_contents(pidf, &chk, NULL, NULL)) {
        if (atoi(chk) == (int)getpid()) unlink(pidf);
        g_free(chk);
    }
    g_object_unref(app);
    return rc;
}

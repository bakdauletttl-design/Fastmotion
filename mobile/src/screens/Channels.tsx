// «Каналы»: мои каналы (меню ⋯: смотреть, открыть, удалить) и «Сейчас в эфире» — эфиры, которые прямо сейчас
// смотрит больше всего людей. Когда каналов уже максимум, вместо ошибки — окно с предложением улучшить тариф.
import { Image } from "expo-image";
import React, { useEffect, useRef, useState } from "react";
import { Linking, Modal, Pressable, ScrollView, TextInput, View } from "react-native";
import { api, Channel, Found, LiveStream, Me, PlatformId } from "../api";
import { L } from "../i18n";
import { c, H1, Icon, isCalm, P, platformColor, platforms } from "../ui";
import Live from "./Live";

function Avatar({ name, platform, uri, size = 40 }: { name: string; platform: PlatformId; uri?: string | null; size?: number }) {
  if (uri) return <Image source={{ uri }} style={{ width: size, height: size, borderRadius: size / 2 }} />;
  return (
    <View style={{ width: size, height: size, borderRadius: size / 2, backgroundColor: isCalm() ? c.raised : platformColor(platform), alignItems: "center", justifyContent: "center" }}>
      <P style={{ color: isCalm() ? c.fg : "#fff", fontWeight: "600", fontSize: size * 0.4 }}>{name.replace("@", "").charAt(0).toUpperCase()}</P>
    </View>
  );
}

const views = (n: number) => n.toLocaleString("ru-RU");
const zr = (n: number) => {
  const a = n % 10, b = n % 100;
  return a === 1 && b !== 11 ? "зритель" : a >= 2 && a <= 4 && (b < 12 || b > 14) ? "зрителя" : "зрителей";
};
// Названия игр как на Twitch: по ним сервер просит список эфиров
const GAMES = ["Just Chatting", "Counter-Strike", "Dota 2", "VALORANT", "Grand Theft Auto V", "League of Legends"];
const LANGS: { id: string | null; title: string }[] = [{ id: null, title: "Все" }, { id: "ru", title: "RU" }, { id: "kk", title: "KZ" }, { id: "en", title: "EN" }];
const NEXT: Record<string, { title: string; text: string }> = {
  free: { title: "Creator", text: "больше каналов, 20 часов обработки и 1080p" },
  trial: { title: "Creator", text: "больше каналов, 20 часов обработки и 1080p" },
  creator: { title: "Pro", text: "больше каналов и 60 часов обработки" },
  standard: { title: "Pro", text: "больше каналов и 60 часов обработки" },
  pro: { title: "Agency", text: "до 5 каналов одновременно и 200 часов обработки" },
  max: { title: "Agency", text: "до 5 каналов одновременно и 200 часов обработки" },
  agency: { title: "Business", text: "сколько угодно каналов, цена по договорённости" },
};

/** Тонкие фишки-фильтры: выбранная белым текстом, остальные серым. Справа затухание: видно, что листается вбок. */
function Filter<T>({ items, value, onChange }: { items: { id: T; title: string }[]; value: T; onChange: (v: T) => void }) {
  return (
    <View>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 18, paddingRight: 40 }}>
        {items.map((it) => (
          <Pressable key={String(it.id)} onPress={() => onChange(it.id)} style={{ paddingVertical: 6 }}>
            <P style={{ fontSize: 14, color: value === it.id ? c.fg : c.dim, fontWeight: value === it.id ? "600" : "400" }}>{it.title}</P>
          </Pressable>
        ))}
      </ScrollView>
      <View pointerEvents="none" style={{ position: "absolute", right: 0, top: 0, bottom: 0, width: 40, flexDirection: "row" }}>
        {[0.15, 0.35, 0.6, 0.85].map((o) => <View key={o} style={{ flex: 1, backgroundColor: c.bg, opacity: o }} />)}
      </View>
    </View>
  );
}

export default function Channels({ me, onChange, onUpgrade, onClose }: { me: Me; onChange: () => void; onUpgrade: () => void; onClose?: () => void }) {
  const [platform, setPlatform] = useState<PlatformId>("twitch");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [found, setFound] = useState<Found[]>([]);
  const [streams, setStreams] = useState<LiveStream[] | null>(null);
  const [game, setGame] = useState<string | null>(null);
  const [lang, setLang] = useState<string | null>(null);
  const [menu, setMenu] = useState<Channel | null>(null);
  const [limit, setLimit] = useState(false);
  const [watching, setWatching] = useState<Channel | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const max = me.plan?.channels ?? 0;
  const full = max > 0 && me.channels.length >= max && me.plan?.id !== "business";
  const mine = new Set(me.channels.map((x) => x.key.toLowerCase()));

  // «Сейчас в эфире» обновляется раз в минуту
  useEffect(() => {
    let on = true;
    const get = () => api.discoverLive(game, lang).then((x) => on && setStreams(x)).catch(() => on && setStreams((l) => l ?? []));
    get();
    const id = setInterval(get, 60000);
    return () => { on = false; clearInterval(id); };
  }, [game, lang]);

  // подсказки по нику (нужен ключ Twitch на сервере; без него просто пусто)
  useEffect(() => {
    if (timer.current) clearTimeout(timer.current);
    const q = text.trim();
    if (q.length < 2 || q.includes("/") || platform !== "twitch") { setFound([]); return; }
    timer.current = setTimeout(() => { api.search(q, platform).then(setFound).catch(() => setFound([])); }, 350);
  }, [text, platform]);

  async function add(channel: string, p: PlatformId = platform) {
    if (!channel.trim()) return;
    if (full) { setLimit(true); return; }
    setBusy(channel);
    setErr(null);
    try {
      await api.addChannel(channel, p);
      setText("");
      setFound([]);
      onChange();
      setStreams((l) => l?.map((x) => (x.name.toLowerCase() === channel.toLowerCase() ? { ...x, added: true } : x)) ?? l);
    } catch (e: any) {
      if (e?.status === 403 && /тариф|plan/i.test(String(e?.message))) setLimit(true);
      else if (e?.status === 402) onUpgrade();
      else setErr(String(e?.message ?? e));
    }
    setBusy(null);
  }

  async function pause(ch: Channel) {
    setMenu(null);
    await api.pauseChannel(ch.key, !ch.paused).catch(() => null);
    onChange();
  }

  async function remove(ch: Channel) {
    setMenu(null);
    await api.removeChannel(ch.key).catch(() => null);
    onChange();
  }

  const next = NEXT[me.plan?.id ?? "free"] ?? NEXT.pro;

  return (
    <View style={{ flex: 1 }}>
      <ScrollView contentContainerStyle={{ paddingBottom: 32 }} keyboardShouldPersistTaps="handled">
        <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
          <H1 style={{ fontWeight: "600" }}>{L("Каналы", "Channels", "Арналар")}</H1>
          {onClose && <Pressable hitSlop={10} onPress={onClose}><P dim>{L("Готово", "Done", "Дайын")}</P></Pressable>}
        </View>

        <View style={{ flexDirection: "row", alignItems: "center", gap: 10, height: 48, borderRadius: 12, borderWidth: 1, borderColor: c.line, paddingHorizontal: 14, marginTop: 18 }}>
          <Icon name="search" size={17} color={c.dim} />
          <TextInput value={text} onChangeText={setText} onSubmitEditing={() => add(text)} autoCapitalize="none" autoCorrect={false}
                     placeholder={L("Ник или ссылка на канал", "Name or channel link", "Арна аты не сілтеме")} placeholderTextColor={c.dim}
                     style={{ flex: 1, color: c.fg, fontSize: 15, height: 46, outlineStyle: "none" } as any} />
          {text.trim() ? <Pressable onPress={() => add(text)}><P style={{ fontWeight: "600" }}>{busy === text ? "…" : L("Добавить", "Add", "Қосу")}</P></Pressable> : null}
        </View>
        <View style={{ marginTop: 10 }}>
          <Filter items={platforms().map((p) => ({ id: p.id, title: p.title }))} value={platform} onChange={setPlatform} />
        </View>
        {err && <P style={{ color: c.danger, fontSize: 13, marginTop: 8 }}>{err}</P>}
        {found.slice(0, 5).map((x, i) => (
          <Pressable key={`${x.name}${i}`} onPress={() => add(x.name, x.platform)} style={{ flexDirection: "row", alignItems: "center", gap: 12, paddingVertical: 10 }}>
            <Avatar name={x.name} platform={x.platform} uri={x.avatar} size={32} />
            <P style={{ flex: 1 }} numberOfLines={1}>{x.display ?? x.title ?? x.name}</P>
            <Icon name="add" size={20} color={c.dim} />
          </Pressable>
        ))}

        <View style={{ flexDirection: "row", justifyContent: "space-between", marginTop: 26, marginBottom: 4 }}>
          <P style={{ fontWeight: "600" }}>{L("Мои каналы", "My channels", "Менің арналарым")}</P>
          <P dim style={{ fontSize: 13 }}>{me.channels.length} {L("из", "of", "/")} {max} · {me.plan?.title ?? "—"}</P>
        </View>
        {me.channels.length === 0 && <P dim style={{ fontSize: 14, paddingVertical: 12 }}>{L("Пока пусто. Добавь канал выше или из списка ниже.", "Empty for now. Add a channel above or from the list below.")}</P>}
        {me.channels.map((ch) => (
          <Pressable key={ch.key} onPress={() => setMenu(ch)} onLongPress={() => setMenu(ch)}
                     style={{ flexDirection: "row", alignItems: "center", gap: 14, paddingVertical: 12, borderTopWidth: 1, borderColor: c.line }}>
            <Avatar name={ch.display ?? ch.name} platform={ch.platform} uri={ch.avatar} />
            <View style={{ flex: 1 }}>
              <P style={{ fontWeight: "600" }} numberOfLines={1}>{ch.display ?? ch.name.replace(/^@/, "")}</P>
              {ch.live ? (
                <P style={{ fontSize: 13, color: c.danger }}>● {L("в эфире", "live", "эфирде")}{ch.viewers != null ? ` · ${views(ch.viewers)} ${L(zr(ch.viewers), "viewers")}` : ""}</P>
              ) : <P dim style={{ fontSize: 13 }}>{ch.platform_title} · {L("офлайн", "offline", "офлайн")}</P>}
              {ch.paused ? <P dim style={{ fontSize: 12 }}>{L("Остановлено, часы не тратятся", "Stopped, no hours used")}</P>
                : ch.live && !ch.recording && ch.rec_text ? <P dim style={{ fontSize: 12 }} numberOfLines={2}>{ch.rec_text}</P> : null}
            </View>
            <Icon name="ellipsis-horizontal" size={20} color={c.dim} />
          </Pressable>
        ))}

        <View style={{ flexDirection: "row", alignItems: "center", gap: 8, marginTop: 30 }}>
          <View style={{ width: 7, height: 7, borderRadius: 4, backgroundColor: c.danger }} />
          <P style={{ fontWeight: "600", flex: 1 }}>{L("Сейчас в эфире", "Live now", "Қазір эфирде")}</P>
          <P dim style={{ fontSize: 13 }}>{L("больше всего зрителей", "most viewers", "көрермен көп")}</P>
        </View>
        <View style={{ marginTop: 8 }}>
          <Filter items={[{ id: null as string | null, title: L("Все игры", "All games", "Барлық ойын") }, ...GAMES.map((g) => ({ id: g as string | null, title: g }))]}
                  value={game} onChange={setGame} />
          <Filter items={LANGS.map((x) => ({ ...x, title: x.id ? x.title : L("Все языки", "All languages", "Барлық тіл") }))} value={lang} onChange={setLang} />
        </View>
        {streams === null && <P dim style={{ paddingVertical: 16 }}>{L("Загружаю…", "Loading…")}</P>}
        {streams !== null && !streams.length && (
          <P dim style={{ paddingVertical: 16, fontSize: 14 }}>{L("Twitch сейчас не ответил. Список обновится через минуту.", "Twitch didn't answer. The list will refresh in a minute.")}</P>
        )}
        {streams?.map((x) => {
          const added = x.added || mine.has(`twitch:${x.name.toLowerCase()}`);
          return (
            <View key={x.name} style={{ flexDirection: "row", gap: 12, paddingVertical: 12, borderTopWidth: 1, borderColor: c.line }}>
              <Pressable onPress={() => Linking.openURL(`https://twitch.tv/${x.name}`)}
                         style={{ width: 128, height: 72, borderRadius: 8, overflow: "hidden", backgroundColor: c.raised }}>
                {x.preview ? <Image source={{ uri: x.preview }} style={{ width: 128, height: 72 }} contentFit="cover" /> : null}
                <View style={{ position: "absolute", left: 5, bottom: 5, backgroundColor: "rgba(0,0,0,0.6)", borderRadius: 4, paddingHorizontal: 5 }}>
                  <P style={{ color: "#fff", fontSize: 11 }}>{views(x.viewers)}</P>
                </View>
              </Pressable>
              <View style={{ flex: 1, gap: 3 }}>
                <P style={{ fontSize: 14, fontWeight: "600" }} numberOfLines={2}>{x.title}</P>
                <P dim style={{ fontSize: 13 }} numberOfLines={1}>{x.display}{x.game ? ` · ${x.game}` : ""}</P>
              </View>
              <Pressable onPress={() => !added && add(x.name, "twitch")} hitSlop={8}
                         style={{ width: 34, height: 34, borderRadius: 17, borderWidth: 1, borderColor: added ? "transparent" : c.line,
                                  alignItems: "center", justifyContent: "center", alignSelf: "center" }}>
                <Icon name={added ? "checkmark" : busy === x.name ? "hourglass-outline" : "add"} size={18} color={added ? c.dim : c.fg} />
              </Pressable>
            </View>
          );
        })}
        <P dim style={{ fontSize: 12, textAlign: "center", marginTop: 14 }}>{L("Список обновляется каждую минуту.", "The list refreshes every minute.", "Тізім әр минут сайын жаңарады.")}</P>
      </ScrollView>

      {/* ⋯ у канала: на телефоне и в браузере одинаково, вместо крестика */}
      <Modal visible={!!menu} transparent animationType="fade" onRequestClose={() => setMenu(null)}>
        <Pressable onPress={() => setMenu(null)} style={{ flex: 1, backgroundColor: "rgba(0,0,0,0.5)", justifyContent: "flex-end" }}>
          {menu && (
            <Pressable style={{ backgroundColor: c.card, borderTopLeftRadius: 18, borderTopRightRadius: 18, padding: 20, paddingBottom: 32, gap: 4 }}>
              <P style={{ fontWeight: "600", marginBottom: 8 }}>{menu.display ?? menu.name.replace(/^@/, "")}</P>
              {menu.live && <Sheet icon="play-outline" title={L("Смотреть эфир", "Watch stream", "Эфирді көру")} onPress={() => { setWatching(menu); setMenu(null); }} />}
              <Sheet icon={menu.paused ? "play" : "stop"} title={menu.paused ? L("Продолжить запись", "Resume recording", "Жазуды жалғастыру") : L("Стоп: не записывать", "Stop recording", "Тоқтату")} onPress={() => pause(menu)} />
              <Sheet icon="open-outline" title={L("Открыть канал", "Open channel", "Арнаны ашу")} onPress={() => { Linking.openURL(menu.url); setMenu(null); }} />
              <Sheet icon="trash-outline" title={L("Удалить из моих каналов", "Remove from my channels", "Өшіру")} danger onPress={() => remove(menu)} />
            </Pressable>
          )}
        </Pressable>
      </Modal>

      {/* лимит каналов: вместо ошибки — понятное предложение */}
      <Modal visible={limit} transparent animationType="fade" onRequestClose={() => setLimit(false)}>
        <Pressable onPress={() => setLimit(false)} style={{ flex: 1, backgroundColor: "rgba(0,0,0,0.5)", justifyContent: "flex-end" }}>
          <Pressable style={{ backgroundColor: c.card, borderTopLeftRadius: 18, borderTopRightRadius: 18, padding: 22, paddingBottom: 34, gap: 10 }}>
            <P style={{ fontSize: 20, fontWeight: "600" }}>{L(`Лимит каналов на тарифе ${me.plan?.title ?? ""}`, `Channel limit on ${me.plan?.title ?? ""}`)}</P>
            <P dim style={{ fontSize: 14, lineHeight: 21 }}>
              {L(`Сейчас ${me.channels.length} из ${max}. На ${next.title}: ${next.text}.`, `You have ${me.channels.length} of ${max}. ${next.title}: more channels and hours.`)}
            </P>
            <Pressable onPress={() => { setLimit(false); onUpgrade(); }}
                       style={{ height: 50, borderRadius: 12, backgroundColor: c.fg, alignItems: "center", justifyContent: "center", marginTop: 10 }}>
              <P style={{ color: c.bg, fontWeight: "600", fontSize: 16 }}>{L("Улучшить тариф", "Upgrade plan", "Тарифті жақсарту")}</P>
            </Pressable>
            <Pressable onPress={() => setLimit(false)} style={{ alignItems: "center", paddingVertical: 8 }}>
              <P dim>{L("Заменить канал", "Replace a channel", "Арнаны ауыстыру")}</P>
            </Pressable>
          </Pressable>
        </Pressable>
      </Modal>

      <Modal visible={!!watching} animationType="slide" onRequestClose={() => setWatching(null)}>
        {watching && <Live channel={watching} me={me} onClose={() => { setWatching(null); onChange(); }} />}
      </Modal>
    </View>
  );
}

function Sheet({ icon, title, onPress, danger }: { icon: React.ComponentProps<typeof Icon>["name"]; title: string; onPress: () => void; danger?: boolean }) {
  return (
    <Pressable onPress={onPress} style={{ flexDirection: "row", alignItems: "center", gap: 14, paddingVertical: 14 }}>
      <Icon name={icon} size={20} color={danger ? c.danger : c.fg} />
      <P style={{ color: danger ? c.danger : c.fg }}>{title}</P>
    </Pressable>
  );
}

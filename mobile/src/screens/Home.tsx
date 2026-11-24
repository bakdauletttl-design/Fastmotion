// Главный экран «Эфир». Минимум на экране: новичок видит путь до первого клипа, остальные — один лучший момент
// и кнопки «Принять / Отклонить». Всё подробное (каждый канал, вся очередь) — в «Все каналы» (EfirAll).
import { Image } from "expo-image";
import React, { useCallback, useEffect, useRef, useState } from "react";
import { Animated, Easing, Linking, Modal, Pressable, RefreshControl, ScrollView, TextInput, View } from "react-native";
import { Acceptance, api, Channel, Clip, Me, PlatformId, RejectReason, Source } from "../api";
import { L } from "../i18n";
import { c, Frame, H1, Icon, isCalm, P, platformColor, platforms } from "../ui";
import Channels from "./Channels";
import { streamClock } from "./Clips";
import CreateClips from "./CreateClips";
import EfirAll from "./EfirAll";
import { ChannelBar, CutButton, Decide, hoursOf, hrs, HoursNote, recState } from "./EfirParts";
import Live from "./Live";
import Editor from "./Editor";
import Scrub, { justScrubbed } from "./Scrub";

const uptime = (since: number) => {
  const t = Math.max(0, Date.now() / 1000 - since);
  return `${Math.floor(t / 3600)}:${String(Math.floor((t % 3600) / 60)).padStart(2, "0")}`;
};
const plural = (n: number, one: string, few: string, many: string) => {
  const a = n % 10, b = n % 100;
  return a === 1 && b !== 11 ? one : a >= 2 && a <= 4 && (b < 12 || b > 14) ? few : many;
};

/** Полоски шагов первого запуска: 1 подключить, 2 ждать момент, 3 первый клип. */
function Steps({ at }: { at: number }) {
  return (
    <View style={{ flexDirection: "row", gap: 6 }}>
      {[0, 1, 2].map((i) => <View key={i} style={{ flex: 1, height: 3, borderRadius: 2, backgroundColor: i <= at ? c.fg : c.line }} />)}
    </View>
  );
}

/** Строка-ссылка с тонкой линией сверху: вместо карточек. */
function Line({ title, value, onPress }: { title: string; value?: string; onPress?: () => void }) {
  return (
    <Pressable onPress={onPress} style={{ flexDirection: "row", alignItems: "center", paddingVertical: 17, borderTopWidth: 1, borderColor: c.line, gap: 8 }}>
      <P style={{ flex: 1, fontSize: 15 }}>{title}</P>
      {value ? <P dim style={{ fontSize: 14 }}>{value}</P> : null}
      {onPress ? <Icon name="chevron-forward" size={16} color={c.dim} /> : null}
    </Pressable>
  );
}

function Avatar({ ch, size }: { ch: Channel; size: number }) {
  if (ch.avatar) return <Image source={{ uri: ch.avatar }} style={{ width: size, height: size, borderRadius: size / 2 }} />;
  return (
    <View style={{ width: size, height: size, borderRadius: size / 2, backgroundColor: isCalm() ? c.raised : platformColor(ch.platform), alignItems: "center", justifyContent: "center" }}>
      <P style={{ color: isCalm() ? c.fg : "#fff", fontWeight: "600", fontSize: size * 0.4 }}>{(ch.display ?? ch.name).replace("@", "")[0].toUpperCase()}</P>
    </View>
  );
}

/** Шаг 1. Новый человек: одна мысль, одно поле, одна кнопка. */
function FirstRun({ onChange, onUpload, onUpgrade }: { onChange: () => void; onUpload: () => void; onUpgrade: () => void }) {
  const [platform, setPlatform] = useState<PlatformId>("twitch");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<{ text: string; plans: boolean } | null>(null);
  const prefix: Record<string, string> = { twitch: "twitch.tv/", youtube: "youtube.com/@", kick: "kick.com/", vk: "vkvideo.ru/@", tiktok: "tiktok.com/@" };
  async function connect() {
    const name = text.trim();
    if (!name || busy) return;
    setBusy(true);
    setErr(null);
    try {
      await api.addChannel(name, platform);
      onChange();
    } catch (e: any) {
      setErr({ text: String(e?.message ?? e), plans: e?.status === 402 || e?.status === 403 });
    }
    setBusy(false);
  }
  return (
    <View style={{ gap: 22 }}>
      <Steps at={0} />
      <View style={{ gap: 10, marginTop: 18 }}>
        <P style={{ fontSize: 30, fontWeight: "600", lineHeight: 36 }}>{L("Не упусти момент,\nпока он горячий", "Catch the moment\nwhile it's hot", "Сәтті жіберіп алма")}</P>
        <P dim style={{ fontSize: 15, lineHeight: 22 }}>
          {L("HypeCut смотрит эфир и присылает клип через минуту после момента. Не через 3 дня.",
             "HypeCut watches the stream and sends a clip a minute after the moment. Not 3 days later.",
             "HypeCut эфирді қарап, сәттен кейін бір минутта клип жібереді.")}
        </P>
      </View>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 16 }}>
        {platforms().map((p) => (
          <Pressable key={p.id} onPress={() => setPlatform(p.id)}>
            <P style={{ fontSize: 14, color: platform === p.id ? c.fg : c.dim, fontWeight: platform === p.id ? "600" : "400" }}>{p.title}</P>
          </Pressable>
        ))}
      </ScrollView>
      <View style={{ flexDirection: "row", alignItems: "center", height: 54, borderRadius: 12, borderWidth: 1, borderColor: c.line, paddingHorizontal: 14 }}>
        <P dim style={{ fontSize: 16 }}>{prefix[platform] ?? ""}</P>
        <TextInput value={text} onChangeText={setText} onSubmitEditing={connect} autoCapitalize="none" autoCorrect={false}
                   placeholder={L("ник стримера", "streamer name", "стример аты")} placeholderTextColor={c.dim}
                   style={{ flex: 1, color: c.fg, fontSize: 16, height: 52, outlineStyle: "none" } as any} />
      </View>
      {err && (
        <Pressable onPress={err.plans ? onUpgrade : undefined}>
          <P style={{ color: c.danger, fontSize: 13 }}>{err.text}{err.plans ? L(" · Тарифы ›", " · Plans ›") : ""}</P>
        </Pressable>
      )}
      <Pressable onPress={connect} disabled={busy}
                 style={{ height: 52, borderRadius: 12, backgroundColor: c.fg, alignItems: "center", justifyContent: "center", opacity: busy || !text.trim() ? 0.5 : 1 }}>
        <P style={{ color: c.bg, fontWeight: "600", fontSize: 16 }}>{busy ? L("Подключаю…", "Connecting…") : L("Подключить канал", "Connect channel", "Арнаны қосу")}</P>
      </Pressable>
      <View style={{ gap: 14, marginTop: 6 }}>
        {[L("Подключаешь канал. Больше ничего настраивать не надо.", "Connect a channel. Nothing else to set up."),
          L("ИИ слушает чат и звук и ищет яркие моменты.", "The AI listens to chat and audio for bright moments."),
          L("Клип приходит сюда и в Telegram. Ты жмёшь «Принять».", "The clip arrives here and in Telegram. You tap Approve.")].map((t, i) => (
          <View key={i} style={{ flexDirection: "row", gap: 14 }}>
            <P dim style={{ width: 14 }}>{i + 1}</P>
            <P dim style={{ flex: 1, fontSize: 14, lineHeight: 20 }}>{t}</P>
          </View>
        ))}
      </View>
      <Pressable onPress={onUpload} style={{ alignItems: "center", paddingVertical: 6 }}>
        <P dim style={{ fontSize: 14, textDecorationLine: "underline" }}>{L("Нет эфира сейчас? Загрузи запись", "Not live now? Upload a recording")}</P>
      </Pressable>
    </View>
  );
}

/** Мягкая пульсация вокруг аватарки, пока ждём первый момент. */
function Pulse({ children }: { children: React.ReactNode }) {
  const a = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    const loop = Animated.loop(Animated.timing(a, { toValue: 1, duration: 2400, easing: Easing.out(Easing.quad), useNativeDriver: false }));
    loop.start();
    return () => loop.stop();
  }, [a]);
  return (
    <View style={{ width: 180, height: 180, alignItems: "center", justifyContent: "center", alignSelf: "center" }}>
      <Animated.View style={{ position: "absolute", width: 180, height: 180, borderRadius: 90, borderWidth: 1, borderColor: c.dim,
                              opacity: a.interpolate({ inputRange: [0, 1], outputRange: [0.5, 0] }),
                              transform: [{ scale: a.interpolate({ inputRange: [0, 1], outputRange: [0.45, 1] }) }] }} />
      {children}
    </View>
  );
}

/** Шаг 2. Канал есть, клипов ещё нет: показываем, что HypeCut работает, и что можно сделать самому. */
function Watching({ me, onAll, onClip, onWatch, onChange }: { me: Me; onAll: () => void; onClip: () => void; onWatch: (ch: Channel) => void; onChange: () => void }) {
  const ch = me.channels.find((x) => x.recording) ?? me.channels.find((x) => x.live) ?? me.channels[0];
  const state = ch.paused ? L("остановлена", "stopped", "тоқтатылды") : ch.recording ? L("идёт", "on", "жүріп жатыр")
    : ch.live ? L("не идёт", "not running", "жүріп жатқан жоқ") : L("ждём эфир", "waiting for stream");
  const rows = [
    [L("Запись эфира", "Recording", "Эфир жазбасы"), state],
    [L("Чат", "Chat", "Чат"), ch.platform === "twitch" ? (ch.recording ? L("слушаю", "listening") : "—") : L("только звук", "audio only")],
    [L("Звук", "Audio", "Дыбыс"), ch.recording ? L("слушаю", "listening") : "—"],
    [L("!clip от зрителей", "Viewers' !clip", "Көрермен !clip"), ch.platform === "twitch" && ch.recording ? L("жду", "waiting") : "—"],
  ];
  async function telegram() {
    try { const r = await api.telegramLink(); Linking.openURL(r.url); } catch {}
  }
  return (
    <View style={{ gap: 20 }}>
      <Steps at={1} />
      <View style={{ gap: 10, marginTop: 18, alignItems: "center" }}>
        <P style={{ fontSize: 28, fontWeight: "600" }}>{ch.live ? L("Слежу за эфиром", "Watching the stream", "Эфирді бақылап отырмын") : L("Жду эфир", "Waiting for the stream", "Эфирді күтіп отырмын")}</P>
        <P dim style={{ fontSize: 14, lineHeight: 21, textAlign: "center" }}>
          {ch.live
            ? L("Первый клип обычно приходит за 5–15 минут. Можно закрыть приложение, мы пришлём уведомление.",
                "The first clip usually comes in 5–15 minutes. You can close the app, we'll notify you.")
            : L("Как только стример включит эфир, HypeCut сам начнёт искать моменты. Ничего нажимать не нужно.",
                "As soon as the streamer goes live, HypeCut starts finding moments. Nothing to press.")}
        </P>
      </View>
      <Pulse><Avatar ch={ch} size={72} /></Pulse>
      <View style={{ alignItems: "center", gap: 4 }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
          {ch.live && <View style={{ width: 7, height: 7, borderRadius: 4, backgroundColor: c.danger }} />}
          <P style={{ fontWeight: "600" }}>{ch.display ?? ch.name.replace(/^@/, "")}</P>
          {ch.live_since ? <P dim style={{ fontSize: 13 }}>{uptime(ch.live_since)}</P> : null}
        </View>
        {ch.game || ch.title ? <P dim numberOfLines={1} style={{ fontSize: 13 }}>{[ch.game, ch.title].filter(Boolean).join(" · ")}</P> : null}
      </View>
      <View>
        {rows.map(([a, b]) => <Line key={a} title={a} value={b} />)}
      </View>
      <ChannelBar ch={ch} onChange={onChange} onWatch={() => onWatch(ch)} />
      {ch.recording && <CutButton ch={ch} onDone={onClip} />}
      {!me.telegram_linked && (
        <Pressable onPress={telegram} style={{ alignItems: "center" }}>
          <P dim style={{ fontSize: 13, textDecorationLine: "underline" }}>{L("Подключить Telegram, чтобы клипы приходили туда", "Connect Telegram to get clips there")}</P>
        </Pressable>
      )}
      <Pressable onPress={onAll} style={{ alignItems: "center" }}>
        <P dim style={{ fontSize: 13 }}>{L("Каналы", "Channels", "Арналар")} · {me.channels.length}/{me.plan?.channels ?? 0} ›</P>
      </Pressable>
    </View>
  );
}

export default function Home({ me, onChange, onUpgrade, onClips }: { me: Me; onChange: () => void; onUpgrade: () => void; onClips: () => void }) {
  const [clips, setClips] = useState<Clip[] | null>(null);
  const [acc, setAcc] = useState<Acceptance | null>(null);
  const [loading, setLoading] = useState(false);
  const [editing, setEditing] = useState<Clip | null>(null);
  const [all, setAll] = useState(false);
  const [manage, setManage] = useState(false);
  const [create, setCreate] = useState(false);
  const [sources, setSources] = useState<Source[]>([]);
  const [watch, setWatch] = useState<Channel | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try { setClips(await api.clips()); } catch { setClips((l) => l ?? []); }
    api.acceptance().then(setAcc).catch(() => null);
    setLoading(false);
  }, []);
  useEffect(() => { load(); api.sources().then(setSources).catch(() => null); }, [load]);
  // эфир и новые моменты обновляются сами: каждые 15 секунд спрашиваем сервер
  useEffect(() => {
    const id = setInterval(() => { onChange(); api.clips().then(setClips).catch(() => null); }, 15000);
    return () => clearInterval(id);
  }, [onChange]);

  function review(id: string, status: "approved" | "rejected", reason?: RejectReason | null) {
    setClips((l) => (l ?? []).map((x) => (x.id === id ? { ...x, status } : x)));
    api.review(id, status, reason).then(() => api.acceptance().then(setAcc)).catch(() => load());
  }

  const list = clips ?? [];
  const live = me.channels.find((x) => x.recording) ?? me.channels.find((x) => x.live) ?? me.channels.find((x) => x.paused) ?? null;
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const found = list.filter((x) => x.kind !== "user" && x.created >= today.getTime() / 1000);
  const pending = list.filter((x) => (x.status ?? "pending") === "pending").sort((a, b) => (b.score ?? 0) - (a.score ?? 0));
  const best = pending[0];
  const approved = list.filter((x) => x.status === "approved" || x.kind === "user").length;
  const h = hoursOf(me);

  let body: React.ReactNode;
  if (!me.channels.length && !sources.length) {
    body = <FirstRun onChange={onChange} onUpload={() => setCreate(true)} onUpgrade={onUpgrade} />;
  } else if (clips !== null && !list.length && me.channels.length) {
    body = <Watching me={me} onAll={() => setManage(true)} onClip={load} onWatch={setWatch} onChange={onChange} />;
  } else {
    body = (
      <View>
        <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
          {live ? (
            <>
              {live.live && <View style={{ width: 7, height: 7, borderRadius: 4, backgroundColor: live.recording ? c.danger : c.dim }} />}
              <P style={{ fontWeight: "600", flex: 1 }} numberOfLines={1}>{live.display ?? live.name.replace(/^@/, "")}</P>
              {live.live_since ? <P dim style={{ fontSize: 14 }}>{uptime(live.live_since)}</P> : null}
            </>
          ) : (
            <P dim style={{ flex: 1 }}>{L("Сейчас никто не в эфире", "Nobody is live now", "Қазір ешкім эфирде емес")}</P>
          )}
          <Pressable hitSlop={8} onPress={() => setAll(true)} style={{ marginLeft: 12 }}>
            <P dim style={{ fontSize: 14 }}>{L("Все каналы ›", "All channels ›", "Барлық арналар ›")}</P>
          </Pressable>
        </View>

        {live && <View style={{ marginTop: 14 }}><ChannelBar ch={live} onChange={onChange} onWatch={live.live ? () => setWatch(live) : undefined} /></View>}

        <View style={{ marginTop: 32, gap: 6 }}>
          <H1 style={{ fontSize: 34, fontWeight: "600" }}>
            {found.length} {L(plural(found.length, "момент", "момента", "моментов"), found.length === 1 ? "moment" : "moments", "сәт")}
          </H1>
          <P dim>{best ? L("лучший сейчас", "best right now", "қазіргі ең үздігі") : L("сегодня", "today", "бүгін")}</P>
        </View>

        {best ? (
          <View style={{ marginTop: 22 }}>
            <Pressable onPress={() => !justScrubbed() && setEditing(best)}
                       style={{ borderRadius: 12, overflow: "hidden", width: "100%", maxWidth: 420, alignSelf: "center" }}>
              <Scrub clip={best} />
            </Pressable>
            <P style={{ fontSize: 19, fontWeight: "600", marginTop: 18 }} numberOfLines={2}>{best.title ?? best.channel}</P>
            <P dim style={{ marginTop: 6, fontSize: 14 }} numberOfLines={1}>
              {[best.stream_at != null ? streamClock(best.stream_at) : null, best.reason,
                best.score != null ? `${best.score} ${L(plural(best.score, "балл", "балла", "баллов"), "pts")}` : null].filter(Boolean).join(" · ")}
            </P>
            <View style={{ marginTop: 22 }}>
              <Decide big key={best.id} onReview={(st, r) => review(best.id, st, r)} />
            </View>
          </View>
        ) : (
          <P dim style={{ marginTop: 22, fontSize: 14, lineHeight: 21 }}>
            {live?.recording
              ? L("Все моменты разобраны. Новые появятся здесь сами.", "All caught up. New moments will appear here.")
              : live?.live || live?.paused ? recState(live).text
              : L("Как только стример включит эфир, HypeCut сам начнёт искать моменты.", "As soon as a streamer goes live, HypeCut starts finding moments.")}
          </P>
        )}

        {live?.recording ? <View style={{ marginTop: 18 }}><CutButton ch={live} onDone={load} /></View> : null}

        <View style={{ marginTop: 30 }}>
          {pending.length > 1 && <Line title={L(`Ещё ${pending.length - 1} ждут`, `${pending.length - 1} more waiting`)} onPress={() => setAll(true)} />}
          <Line title={L("Мои клипы", "My clips", "Менің клиптерім")}
                value={[String(approved), acc?.rate != null ? L(`принимаешь ${Math.round(acc.rate * 100)}%`, `${Math.round(acc.rate * 100)}% approved`) : null].filter(Boolean).join(" · ")}
                onPress={onClips} />
          {h && h.share < 0.8 && h.left > 0 && <Line title={L("Часы", "Hours", "Сағат")} value={`${hrs(h.used)} ${L("из", "of")} ${hrs(h.total)}`} onPress={onUpgrade} />}
          <HoursNote me={me} onUpgrade={onUpgrade} />
          <Line title={L("Клипы из записи или ссылки", "Clips from a recording or link")} onPress={() => setCreate(true)} />
        </View>
      </View>
    );
  }

  return (
    <View style={{ flex: 1 }}>
      <ScrollView contentContainerStyle={{ paddingTop: 8, paddingBottom: 32 }}
                  refreshControl={<RefreshControl refreshing={loading} onRefresh={() => { load(); onChange(); }} tintColor={c.dim} />}>
        {body}
      </ScrollView>

      <Modal visible={all} animationType="slide" onRequestClose={() => setAll(false)}>
        <View style={{ flex: 1, backgroundColor: c.bg, padding: 16 }}><Frame>
          <EfirAll me={me} onChange={onChange} onUpgrade={() => { setAll(false); onUpgrade(); }}
                   onClips={() => { setAll(false); onClips(); }} onClose={() => { setAll(false); load(); }} />
        </Frame></View>
      </Modal>
      <Modal visible={!!editing} animationType="slide" onRequestClose={() => setEditing(null)}>
        {editing && <Editor clip={editing} me={me} onClose={() => setEditing(null)} />}
      </Modal>
      <Modal visible={create} animationType="slide" onRequestClose={() => setCreate(false)}>
        <CreateClips me={me} onClose={() => setCreate(false)} onLive={() => { setCreate(false); setManage(true); }}
                     onStarted={(x) => { setCreate(false); setSources((l) => [x, ...l.filter((y) => y.id !== x.id)]); onChange(); }}
                     onPlans={() => { setCreate(false); onUpgrade(); }} />
      </Modal>
      <Modal visible={manage} animationType="slide" onRequestClose={() => setManage(false)}>
        <View style={{ flex: 1, backgroundColor: c.bg, padding: 16 }}><Frame>
          <Channels me={me} onChange={onChange} onClose={() => setManage(false)} onUpgrade={() => { setManage(false); onUpgrade(); }} />
        </Frame></View>
      </Modal>
      <Modal visible={!!watch} animationType="slide" onRequestClose={() => setWatch(null)}>
        {watch && <Live channel={me.channels.find((x) => x.key === watch.key) ?? watch} me={me} onClose={() => { setWatch(null); load(); }} />}
      </Modal>
    </View>
  );
}

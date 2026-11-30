// «Эфир» v0.4: список всех моих каналов. Нажал на канал — раскрылся: эфир без звука, статус, Смотреть эфир / Стоп,
// кнопка «Клип», клипы канала с «Принять / Отклонить». Внизу «Сейчас в эфире» с «+ Добавить».
import React, { useEffect, useState } from "react";
import { Image, Pressable, useWindowDimensions, View } from "react-native";
import { api, Channel, Clip, LiveStream, Me, RejectReason, withToken } from "../api";
import { L } from "../i18n";
import { c, Icon, P } from "../ui";
import { streamClock } from "./Clips";
import { CutButton, Decide, recState } from "./EfirParts";
import { TwitchEmbed } from "./Live";

const norm = (k: string) => k.replace("@", "").toLowerCase();
const num = (n: number) => n.toLocaleString("ru-RU");

type Review = (id: string, st: "approved" | "rejected", reason?: RejectReason | null) => void;

function Row({ ch, clips, open, onToggle, onChange, onOpenClip, onReview, onWatch }: {
  ch: Channel; clips: Clip[]; open: boolean; onToggle: () => void; onChange: () => void;
  onOpenClip: (cl: Clip) => void; onReview: Review; onWatch: () => void;
}) {
  const win = useWindowDimensions();
  // превью эфира маленькое: не больше ~30% высоты экрана
  const vw = Math.min(win.width - 40, 400, Math.round(Math.max(120, Math.min(win.height * 0.3, 225)) * 16 / 9));
  const st = recState(ch);
  const mine = clips.filter((cl) => norm(cl.channel_key) === norm(ch.key));
  const waiting = mine.filter((cl) => (cl.status ?? "pending") === "pending").sort((a, b) => (b.score ?? 0) - (a.score ?? 0));
  const shown = [...waiting, ...mine.filter((cl) => (cl.status ?? "pending") !== "pending")].slice(0, 8);
  const [busy, setBusy] = useState(false);
  const embed = ch.platform === "twitch" && ch.live && !ch.paused;

  async function toggle() {
    setBusy(true);
    try { await api.pauseChannel(ch.key, !ch.paused); onChange(); } catch {}
    setBusy(false);
  }

  return (
    <View style={{ borderTopWidth: 1, borderColor: c.line }}>
      <Pressable onPress={onToggle} style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", gap: 12, paddingVertical: 14, opacity: pressed ? 0.7 : 1 })}>
        <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: ch.live ? c.danger : c.line }} />
        <View style={{ flex: 1 }}>
          <P style={{ fontWeight: "600", fontSize: 16 }} numberOfLines={1}>{ch.display ?? ch.name.replace(/^@/, "")}</P>
          <P dim style={{ fontSize: 13 }} numberOfLines={1}>
            {ch.live
              ? [L("в эфире", "live", "эфирде"), ch.viewers != null ? `${num(ch.viewers)} ${L("зрителей", "viewers")}` : null, ch.game].filter(Boolean).join(" · ")
              : L("не в эфире", "offline", "эфирде емес")}
          </P>
        </View>
        {waiting.length > 0 && <P style={{ fontSize: 13 }}>{waiting.length} {L("ждут", "waiting", "күтуде")}</P>}
        <Icon name={open ? "chevron-up" : "chevron-down"} size={18} color={c.dim} />
      </Pressable>
      {open && (
        <View style={{ paddingBottom: 18, gap: 12 }}>
          {embed ? (
            <View style={{ width: vw, aspectRatio: 16 / 9, borderRadius: 10, overflow: "hidden", backgroundColor: "#000" }}>
              <TwitchEmbed name={ch.name.replace(/^@/, "")} muted />
            </View>
          ) : null}
          <P dim style={{ fontSize: 13 }}>{st.text}</P>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 18 }}>
            {ch.live && (
              <Pressable hitSlop={8} onPress={onWatch} style={{ flexDirection: "row", alignItems: "center", gap: 5 }}>
                <Icon name="expand-outline" size={13} color={c.fg} />
                <P style={{ fontSize: 14 }}>{L("Смотреть эфир", "Watch", "Көру")}</P>
              </Pressable>
            )}
            <Pressable hitSlop={8} disabled={busy} onPress={toggle} style={{ flexDirection: "row", alignItems: "center", gap: 5, opacity: busy ? 0.5 : 1 }}>
              <Icon name={ch.paused ? "play" : "stop"} size={13} color={ch.paused ? c.fg : c.danger} />
              <P style={{ fontSize: 14 }}>{ch.paused ? L("Продолжить", "Resume", "Жалғастыру") : L("Стоп", "Stop", "Тоқтату")}</P>
            </Pressable>
          </View>
          {ch.recording && <CutButton ch={ch} onDone={onChange} />}
          <P style={{ fontWeight: "600", marginTop: 6 }}>{L("Клипы", "Clips", "Клиптер")}</P>
          {!shown.length && (
            <P dim style={{ fontSize: 13 }}>
              {ch.recording
                ? L("Пока нет. Первый клип обычно через 5–15 минут.", "None yet. The first clip usually comes in 5–15 minutes.")
                : L("Клипы появятся, когда стример будет в эфире.", "Clips appear when the streamer is live.")}
            </P>
          )}
          {shown.map((cl) => {
            const pending = (cl.status ?? "pending") === "pending";
            return (
              <View key={cl.id} style={{ gap: 8 }}>
                <Pressable onPress={() => onOpenClip(cl)} style={{ flexDirection: "row", alignItems: "center", gap: 10 }}>
                  {cl.thumb ? <Image source={{ uri: withToken(cl.thumb) }} style={{ width: 96, height: 54, borderRadius: 6, backgroundColor: c.card }} /> : null}
                  <View style={{ flex: 1 }}>
                    <P style={{ fontSize: 14 }} numberOfLines={1}>{cl.title ?? L("Момент", "Moment")}</P>
                    <P dim style={{ fontSize: 12 }} numberOfLines={1}>
                      {[cl.stream_at != null ? L(`на ${streamClock(cl.stream_at)} эфира`, `at ${streamClock(cl.stream_at)}`) : null,
                        cl.reason,
                        pending ? null : cl.status === "rejected" ? L("отклонён", "rejected") : L("принят", "approved")].filter(Boolean).join(" · ")}
                    </P>
                  </View>
                </Pressable>
                {pending && <Decide key={cl.id} onReview={(st2, reason) => onReview(cl.id, st2, reason)} />}
              </View>
            );
          })}
        </View>
      )}
    </View>
  );
}

/** «Сейчас в эфире»: кто из стримеров в эфире прямо сейчас, добавить в один тап. */
function LiveNow({ me, onChange }: { me: Me; onChange: () => void }) {
  const [list, setList] = useState<(LiveStream & { added?: boolean })[] | null>(null);
  const [err, setErr] = useState<string | null>(null);

  async function add(s: LiveStream) {
    setErr(null);
    try {
      await api.addChannel(s.name, "twitch");
      setList((l) => l?.map((x) => (x.name === s.name ? { ...x, added: true } : x)) ?? l);
      onChange();
    } catch (e: any) {
      setErr(String(e?.message ?? e));
    }
  }

  useEffect(() => {
    let alive = true;
    const load = () => api.discoverLive(null, null).then((l) => alive && setList(l.slice(0, 6))).catch(() => alive && setList([]));
    load();
    const t = setInterval(load, 60000);
    return () => { alive = false; clearInterval(t); };
  }, []);

  if (list !== null && !list.length) return null;
  const have = new Set(me.channels.map((ch) => norm(ch.name)));
  return (
    <View style={{ marginTop: 28 }}>
      <P style={{ fontWeight: "600", fontSize: 16, marginBottom: 6 }}>{L("Сейчас в эфире", "Live now", "Қазір эфирде")}</P>
      {list === null && <P dim style={{ fontSize: 13 }}>{L("Загружаю…", "Loading…")}</P>}
      {list?.map((s) => {
        const added = s.added || have.has(norm(s.name));
        return (
          <View key={s.name} style={{ flexDirection: "row", alignItems: "center", gap: 12, paddingVertical: 10, borderTopWidth: 1, borderColor: c.line }}>
            <View style={{ flex: 1 }}>
              <P style={{ fontSize: 14, fontWeight: "600" }} numberOfLines={1}>{s.display}</P>
              <P dim style={{ fontSize: 12 }} numberOfLines={1}>{[s.game, `${num(s.viewers)} ${L("зрителей", "viewers")}`].filter(Boolean).join(" · ")}</P>
            </View>
            <Pressable hitSlop={8} disabled={added} onPress={() => add(s)}>
              <P dim={added} style={{ fontSize: 14 }}>{added ? L("добавлен", "added", "қосылды") : L("+ Добавить", "+ Add", "+ Қосу")}</P>
            </Pressable>
          </View>
        );
      })}
      {err && <P style={{ color: c.danger, fontSize: 13 }}>{err}</P>}
    </View>
  );
}

export default function EfirList({ me, clips, onChange, onOpenClip, onReview, onWatch, footer }: {
  me: Me; clips: Clip[]; onChange: () => void; onOpenClip: (cl: Clip) => void; onReview: Review;
  onWatch: (ch: Channel) => void; footer?: React.ReactNode;
}) {
  const list = [...me.channels].sort((a, b) => Number(!!b.live) - Number(!!a.live));
  const [open, setOpen] = useState<string | null>(list.find((ch) => ch.live)?.key ?? list[0]?.key ?? null);
  return (
    <View>
      <View style={{ flexDirection: "row", alignItems: "baseline", marginBottom: 8 }}>
        <P style={{ fontWeight: "600", fontSize: 17, flex: 1 }}>{L("Мои каналы", "My channels", "Менің арналарым")}</P>
        <P dim style={{ fontSize: 13 }}>{me.channels.length} {L("из", "of", "/")} {me.plan?.channels ?? 0}</P>
      </View>
      {list.map((ch) => (
        <Row key={ch.key} ch={ch} clips={clips} open={open === ch.key} onToggle={() => setOpen((k) => (k === ch.key ? null : ch.key))}
             onChange={onChange} onOpenClip={onOpenClip} onReview={onReview} onWatch={() => onWatch(ch)} />
      ))}
      <View style={{ borderTopWidth: 1, borderColor: c.line }} />
      {footer}
      <LiveNow me={me} onChange={onChange} />
    </View>
  );
}

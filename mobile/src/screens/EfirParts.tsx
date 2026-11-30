// Общие детали экрана «Эфир»: отклонение с причиной, клип последних 30 секунд, остаток часов.
import React, { useEffect, useRef, useState } from "react";
import { Animated, Pressable, View } from "react-native";
import { api, Channel, Clip, Me, RejectReason } from "../api";
import { L } from "../i18n";
import { c, Icon, IconName, P } from "../ui";

export const REASONS = (): { id: RejectReason; title: string; icon: React.ComponentProps<typeof Icon>["name"] }[] => [
  { id: "boring", title: L("Скучно", "Boring", "Қызық емес"), icon: "bed-outline" },
  { id: "ai_error", title: L("Ошибка ИИ", "AI mistake", "ЖИ қатесі"), icon: "hardware-chip-outline" },
  { id: "wrong_part", title: L("Не тот кусок", "Wrong part", "Басқа кесінді"), icon: "cut-outline" },
  { id: "bad_audio", title: L("Плохой звук", "Bad audio", "Дыбыс нашар"), icon: "volume-mute-outline" },
  { id: "length", title: L("Длинно / коротко", "Too long / short", "Ұзын / қысқа"), icon: "timer-outline" },
];

/** «Почему отклоняешь?»: плавно выезжает, закрывается сам после выбора. Ответ уходит на сервер для обучения ИИ. */
export function RejectPanel({ onDone }: { onDone: (reason: RejectReason | null) => void }) {
  const a = useRef(new Animated.Value(0)).current;
  useEffect(() => { Animated.timing(a, { toValue: 1, duration: 220, useNativeDriver: false }).start(); }, [a]);
  function pick(r: RejectReason | null) {
    Animated.timing(a, { toValue: 0, duration: 160, useNativeDriver: false }).start(() => onDone(r));
  }
  return (
    <Animated.View style={{ opacity: a, transform: [{ translateY: a.interpolate({ inputRange: [0, 1], outputRange: [-8, 0] }) }],
                            maxHeight: a.interpolate({ inputRange: [0, 1], outputRange: [0, 260] }), overflow: "hidden" }}>
      <View style={{ paddingTop: 14, gap: 12 }}>
        <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
          <P style={{ fontWeight: "600" }}>{L("Почему отклоняешь?", "Why reject?", "Неге қабылдамайсыз?")}</P>
          <Pressable hitSlop={10} onPress={() => pick(null)}><P dim style={{ fontSize: 13 }}>{L("Пропустить", "Skip", "Өткізу")}</P></Pressable>
        </View>
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
          {REASONS().map((r) => (
            <Pressable key={r.id} onPress={() => pick(r.id)}
                       style={{ flexDirection: "row", gap: 6, alignItems: "center", borderWidth: 1, borderColor: c.line, borderRadius: 999,
                                paddingHorizontal: 12, height: 34 }}>
              <Icon name={r.icon} size={15} color={c.dim} />
              <P style={{ fontSize: 13 }}>{r.title}</P>
            </Pressable>
          ))}
        </View>
        <P dim style={{ fontSize: 12 }}>{L("Ответ учит ИИ под твой вкус.", "Your answer teaches the AI your taste.", "Жауап ЖИ-ді үйретеді.")}</P>
      </View>
    </Animated.View>
  );
}

/** Две кнопки решения. «Отклонить» сначала спрашивает причину. */
export function Decide({ onReview, big }: { onReview: (st: "approved" | "rejected", reason?: RejectReason | null) => void; big?: boolean }) {
  const [asking, setAsking] = useState(false);
  const h = big ? 50 : 40;
  return (
    <View>
      <View style={{ flexDirection: "row", gap: 10 }}>
        <Pressable onPress={() => setAsking((v) => !v)}
                   style={{ flex: 1, height: h, borderRadius: 12, borderWidth: 1, borderColor: asking ? c.fg : c.line, alignItems: "center", justifyContent: "center" }}>
          <P style={{ fontWeight: "600", color: c.dim }}>{L("Отклонить", "Reject", "Қабылдамау")}</P>
        </Pressable>
        <Pressable onPress={() => onReview("approved")}
                   style={{ flex: 1, height: h, borderRadius: 12, backgroundColor: c.fg, alignItems: "center", justifyContent: "center" }}>
          <P style={{ fontWeight: "600", color: c.bg }}>{L("Принять", "Approve", "Қабылдау")}</P>
        </Pressable>
      </View>
      {asking && <RejectPanel onDone={(r) => { setAsking(false); onReview("rejected", r); }} />}
    </View>
  );
}

/** «Клип последних 30 с»: сервер вырезает последние 30 секунд из буфера эфира, только для тебя. */
export function CutButton({ ch, onDone }: { ch: Channel; onDone?: (clip: Clip) => void }) {
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  async function cut() {
    if (busy) return;
    setBusy(true);
    setNote(null);
    try {
      const clip = await api.cut(ch.key, 30, 0);
      setNote(L("Готово. Клип уже в «Мои клипы»", "Done. The clip is in My clips", "Дайын. Клип «Менің клиптерім» ішінде"));
      onDone?.(clip);
    } catch (e: any) {
      setNote(String(e?.message ?? e));
    }
    setBusy(false);
  }
  return (
    <View style={{ gap: 6 }}>
      <Pressable onPress={cut} disabled={busy}
                 style={{ flexDirection: "row", gap: 8, alignItems: "center", justifyContent: "center", height: 44, borderRadius: 12,
                          borderWidth: 1, borderColor: c.line, opacity: busy ? 0.6 : 1 }}>
        <Icon name="cut-outline" size={17} color={c.fg} />
        <P style={{ fontWeight: "600", fontSize: 14 }}>
          {busy ? L("Вырезаю… ~15 с", "Cutting… ~15 s", "Кесіп жатырмын…") : L("Клип последних 30 с", "Clip the last 30 s", "Соңғы 30 с клип")}
        </P>
      </Pressable>
      {note && <P dim style={{ fontSize: 12, textAlign: "center" }}>{note}</P>}
    </View>
  );
}

/** Часы обработки: сколько потрачено и сколько осталось. null, если у тарифа нет лимита часов. */
export function hoursOf(me: Me) {
  const total = me.plan?.hours;
  if (total == null) return null;
  const used = me.usage?.hours_used ?? 0, extra = me.usage?.hours_extra ?? 0;
  const left = Math.max(0, total - used) + extra;
  return { total, used: Math.min(used, total), extra, left, share: total ? Math.min(1, used / total) : 1 };
}
export const hrs = (h: number) => (h >= 10 ? Math.round(h) : Math.round(h * 10) / 10).toString().replace(".", ",");

/** Появляется, когда потрачено 80% часов, и подсказывает добавить. Если часы кончились, запись уже стоит. */
export function HoursNote({ me, onUpgrade }: { me: Me; onUpgrade: () => void }) {
  const h = hoursOf(me);
  if (!h || (h.share < 0.8 && h.left > 0)) return null;
  const out = h.left <= 0;
  return (
    <Pressable onPress={onUpgrade} style={{ paddingVertical: 16, gap: 10, borderTopWidth: 1, borderColor: c.line }}>
      <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
        <P style={{ fontWeight: "600" }}>
          {out ? L("Часы закончились", "Hours are over", "Сағат бітті") : L(`Часы · ${hrs(h.used)} из ${hrs(h.total)}`, `Hours · ${hrs(h.used)} of ${hrs(h.total)}`)}
        </P>
        <P style={{ color: c.accent, fontWeight: "600" }}>{L("Добавить", "Add", "Қосу")}</P>
      </View>
      <View style={{ height: 3, borderRadius: 2, backgroundColor: c.line }}>
        <View style={{ height: 3, borderRadius: 2, width: `${Math.round(h.share * 100)}%`, backgroundColor: out ? c.danger : c.dim }} />
      </View>
      <P dim style={{ fontSize: 13 }}>
        {out ? L("Запись эфира остановлена. Добавь часы или смени тариф, и HypeCut продолжит.",
                 "Recording is paused. Add hours or upgrade and HypeCut will continue.", "Жазба тоқтады. Сағат қосыңыз.")
             : L(`Осталось ${hrs(h.left)} ч. Добавь часы, чтобы не пропустить моменты.`, `${hrs(h.left)} h left. Add hours so you don't miss moments.`)}
      </P>
    </Pressable>
  );
}

/** Что сейчас с записью канала, простыми словами. */
export function recState(ch: Channel): { text: string; ok: boolean } {
  if (ch.paused) return { text: L("Остановлено: не пишу, часы не тратятся", "Stopped: not recording, no hours used", "Тоқтатылды: жазбаймын, сағат жұмсалмайды"), ok: false };
  if (ch.recording) return { text: L("Идёт запись, ищу моменты", "Recording, finding moments", "Жазып жатырмын"), ok: true };
  if (ch.live) return { text: ch.rec_text || L("Стример в эфире, подключаюсь к записи…", "Streamer is live, connecting…"), ok: false };
  return { text: L("Стример не в эфире, жду начала", "Streamer is offline, waiting", "Стример эфирде емес, күтемін"), ok: false };
}

/** Строка канала: имя, статус записи и текстовые кнопки «Смотреть эфир · Стоп · Все каналы ›». Стоп выключает запись, часы не тратятся. */
export function ChannelBar({ ch, onWatch, onChange, onAll, noName }: { ch: Channel; onWatch?: () => void; onChange: () => void; onAll?: () => void; noName?: boolean }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const st = recState(ch);
  async function toggle() {
    setBusy(true); setErr(null);
    try { await api.pauseChannel(ch.key, !ch.paused); onChange(); }
    catch (e: any) { setErr(String(e?.message ?? e)); }
    setBusy(false);
  }
  const link = (title: string, onPress: () => void, icon?: IconName, color?: string) => (
    <Pressable hitSlop={8} onPress={onPress} disabled={busy}
               style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", gap: 5, opacity: pressed || busy ? 0.5 : 1 })}>
      {icon && <Icon name={icon} size={13} color={color ?? c.fg} />}
      <P style={{ fontSize: 14 }}>{title}</P>
    </Pressable>
  );
  return (
    <View style={{ gap: 6 }}>
      {!noName && (
        <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
          <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: st.ok ? c.danger : c.dim }} />
          <P style={{ fontWeight: "600", fontSize: 17, flexShrink: 1 }} numberOfLines={1}>{ch.display ?? ch.name.replace(/^@/, "")}</P>
          {ch.live && <P dim style={{ fontSize: 13 }}>{L("в эфире", "live", "эфирде")}</P>}
        </View>
      )}
      <P dim style={{ fontSize: 13 }}>{st.text}</P>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 18, marginTop: 4 }}>
        {onWatch && ch.live && link(L("Смотреть эфир", "Watch", "Көру"), onWatch, "play-outline")}
        {link(ch.paused ? L("Продолжить", "Resume", "Жалғастыру") : L("Стоп", "Stop", "Тоқтату"), toggle,
              ch.paused ? "play" : "stop", ch.paused ? c.fg : c.danger)}
        {onAll && link(L("Все каналы ›", "All channels ›", "Барлық арналар ›"), onAll)}
      </View>
      {err && <P style={{ color: c.danger, fontSize: 13 }}>{err}</P>}
    </View>
  );
}

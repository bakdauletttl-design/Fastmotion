// Главный экран «Эфир». Новичок видит путь до первого клипа (FirstRun), остальные — список своих каналов (EfirList):
// канал раскрывается, внутри эфир, Стоп, «Клип» и клипы с «Принять / Отклонить».
import { APP_VERSION } from "../version";
import React, { useCallback, useEffect, useState } from "react";
import { Modal, Pressable, RefreshControl, ScrollView, TextInput, View } from "react-native";
import { Acceptance, api, Channel, Clip, Me, PlatformId, RejectReason, Source } from "../api";
import { L } from "../i18n";
import { c, Frame, Icon, P, platforms } from "../ui";
import Channels from "./Channels";
import CreateClips from "./CreateClips";
import EfirAll from "./EfirAll";
import EfirList from "./EfirList";
import { hoursOf, hrs, HoursNote } from "./EfirParts";
import Live from "./Live";
import Editor from "./Editor";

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
  const approved = list.filter((x) => x.status === "approved" || x.kind === "user").length;
  const h = hoursOf(me);

  // v0.4: «Эфир» = список всех моих каналов, каждый раскрывается (EfirList)
  const body = !me.channels.length && !sources.length
    ? <FirstRun onChange={onChange} onUpload={() => setCreate(true)} onUpgrade={onUpgrade} />
    : (
      <View>
        <EfirList me={me} clips={list} onChange={() => { onChange(); load(); }} onOpenClip={setEditing} onReview={review} onWatch={setWatch}
                  footer={
                    <View style={{ marginTop: 24 }}>
                      <Line title={L("Мои клипы", "My clips", "Менің клиптерім")} value={String(approved)} onPress={onClips} />
                      {h && h.share < 0.8 && h.left > 0 && <Line title={L("Часы", "Hours", "Сағат")} value={`${hrs(h.used)} ${L("из", "of")} ${hrs(h.total)}`} onPress={onUpgrade} />}
                      <HoursNote me={me} onUpgrade={onUpgrade} />
                      <Line title={L("Клипы из записи или ссылки", "Clips from a recording or link")} onPress={() => setCreate(true)} />
                    </View>
                  } />
        <P dim style={{ fontSize: 11, textAlign: "center", marginTop: 24, opacity: 0.6 }}>HypeCut {APP_VERSION}</P>
      </View>
    );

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

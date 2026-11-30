import { APP_VERSION } from "../version";
import React, { useEffect, useState } from "react";
import { Alert, Animated, Image, Linking, Modal, Platform, Pressable, ScrollView, Share, Switch, TextInput, View } from "react-native";
import * as ImagePicker from "expo-image-picker";
import { getSettings, saveSettings, Settings } from "../settings";
import { api, Me, setToken, Speed } from "../api";
import { Button, c, Chips, H1, Icon, IconName, P, s, Tag, THEMES, ThemeId } from "../ui";
import { L, locale } from "../i18n";
import { API_URL } from "../config";
import { hoursLeft } from "./Plans";
import Trust from "./Trust";

// полоска «потрачено из лимита»
function Meter({ label, used, limit }: { label: string; used: number; limit: number | null }) {
  const part = limit ? Math.min(used / limit, 1) : 0;
  return (
    <View style={{ gap: 6 }}>
      <View style={s.row}>
        <P dim style={{ fontSize: 14, flexShrink: 1 }} numberOfLines={1}>{label}</P>
        <P style={{ fontSize: 14, fontWeight: "700" }}>{used}{limit ? ` ${L("из", "of")} ${limit}` : ""}</P>
      </View>
      {limit ? (
        <View style={{ height: 6, borderRadius: 3, backgroundColor: c.line, overflow: "hidden" }}>
          <View style={{ width: `${part * 100}%`, height: 6, backgroundColor: part >= 1 ? c.danger : c.accent }} />
        </View>
      ) : null}
    </View>
  );
}

const themeNames = (): [ThemeId, string][] => [
  ["calm", L("Минимализм", "Minimal", "Минимализм")], ["emerald", L("Изумруд", "Emerald")], ["light", L("Светлая", "Light")], ["neon", L("Неон", "Neon")], ["sunset", L("Закат", "Sunset")],
];

// Тема и язык: меняются сразу, без перезапуска
function Look({ onLook }: { onLook: () => void }) {
  const cur = getSettings();
  async function set(patch: Partial<Settings>) {
    await saveSettings(patch);
    onLook();
  }
  return (
    <View style={[s.card, { gap: 14 }]}>
      <P style={{ fontWeight: "700" }}>{L("Оформление", "Appearance")}</P>
      <View style={{ flexDirection: "row", gap: 10 }}>
        {themeNames().map(([id, name]) => {
          const t = THEMES[id];
          const on = cur.theme === id;
          return (
            <Pressable key={id} onPress={() => set({ theme: id, themePicked: true })} style={{ flex: 1, alignItems: "center", gap: 6 }}>
              <View style={{ width: "100%", aspectRatio: 0.8, borderRadius: 14, backgroundColor: t.bg, padding: 8, gap: 5,
                             borderWidth: 2, borderColor: on ? c.accent : c.line, justifyContent: "flex-end" }}>
                <View style={{ height: 8, width: "70%", borderRadius: 4, backgroundColor: t.fg, opacity: 0.85 }} />
                <View style={{ height: 6, width: "50%", borderRadius: 3, backgroundColor: t.dim }} />
                <View style={{ height: 14, borderRadius: 7, backgroundColor: t.accent, marginTop: 4 }} />
              </View>
              <P style={{ fontSize: 12, fontWeight: on ? "700" : "500", color: on ? c.fg : c.dim }}>{name}</P>
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

// Пожелания: чего не хватает в приложении. Письмо приходит нам, мы читаем и добавляем
function Wish() {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  async function send() {
    if (text.trim().length < 3) return;
    setBusy(true);
    try {
      await api.feedback(text.trim());
      setText("");
      setSent(true);
    } catch (e: any) {
      Alert.alert(L("Не отправилось", "Not sent", "Жіберілмеді"), String(e?.message ?? e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <View style={[s.card, { gap: 12 }]}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
        <Icon name="bulb-outline" size={20} color={c.accent} />
        <P style={{ fontWeight: "700" }}>{L("Пожелания", "Suggestions", "Ұсыныстар")}</P>
      </View>
      <P dim style={{ fontSize: 13 }}>
        {L("Чего-то не хватает? Напиши нам. Мы читаем каждое сообщение и добавляем то, что просят чаще всего.",
           "Missing something? Tell us. We read every message and build what people ask for most.",
           "Бірдеңе жетпей ме? Бізге жаз. Әр хатты оқимыз және жиі сұралғанын қосамыз.")}
      </P>
      {sent ? (
        <View style={{ flexDirection: "row", gap: 8, alignItems: "center" }}>
          <Icon name="checkmark-circle" size={20} color={c.accent} />
          <P style={{ flex: 1 }}>{L("Спасибо! Получили, посмотрим.", "Thanks! Got it, we'll take a look.", "Рахмет! Алдық, қараймыз.")}</P>
          <Pressable onPress={() => setSent(false)}><P style={{ color: c.accent }}>{L("Ещё", "More", "Тағы")}</P></Pressable>
        </View>
      ) : (
        <>
          <TextInput style={[s.input, { height: 96, paddingTop: 12, textAlignVertical: "top" }]} multiline value={text} onChangeText={setText} maxLength={2000}
                     placeholder={L("Например: хочу шаблоны для Reels", "E.g. I want Reels templates", "Мысалы: Reels үлгілері керек")} placeholderTextColor={c.dim} />
          <Button icon="send" title={L("Отправить", "Send", "Жіберу")} busy={busy} disabled={text.trim().length < 3} onPress={send} />
        </>
      )}
    </View>
  );
}


// Скорость: от момента в эфире до готового клипа и сколько работы на час стрима (для цены и обещаний на сайте)
function SpeedCard() {
  const [sp, setSp] = useState<Speed | null>(null);
  useEffect(() => {
    const load = () => api.speed().then(setSp).catch(() => null);
    load();
    const id = setInterval(load, 15000);
    return () => clearInterval(id);
  }, []);
  const sec = (x?: number | null) => (x == null ? "—" : `${String(x).replace(".", ",")} ${L("с", "s")}`);
  const rows: [string, string][] = sp ? [
    [L("Рендер клипа", "Clip render"), sec(sp.cut)],
    [L("Субтитры (распознавание речи)", "Captions (speech)"), sec(sp.speech)],
    [L("Заголовок", "Title"), sec(sp.title)],
    [L("Доставка", "Delivery"), sec(sp.deliver)],
    [L("Ждём хвост клипа после момента", "Waiting for the clip tail"), sec(sp.wait_postroll)],
    [L("Работы на 1 с клипа", "Work per 1 s of clip"), sp.work_per_clip_second == null ? "—" : `${String(sp.work_per_clip_second).replace(".", ",")} ${L("с", "s")}`],
    [L("Записано эфира", "Stream recorded"), `${String(sp.stream_hours ?? 0).replace(".", ",")} ${L("ч", "h")}`],
    [L("Анализ звука на 1 ч эфира", "Audio analysis per stream hour"), sec(sp.analysis_per_stream_hour)],
  ] : [];
  return (
    <View style={[s.card, { gap: 10 }]}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
        <Icon name="speedometer-outline" size={20} color={c.accent} />
        <P style={{ fontWeight: "800", flex: 1 }}>{L("Скорость (тест)", "Speed (test)", "Жылдамдық (тест)")}</P>
        <Tag>{sp?.clips ?? 0} {L("клипов", "clips")}</Tag>
      </View>
      <View style={{ backgroundColor: c.bg, borderRadius: 12, padding: 12 }}>
        <P dim style={{ fontSize: 12 }}>{L("От момента в эфире до клипа в приложении (медиана)", "From the moment to the clip in the app (median)")}</P>
        <P style={{ fontSize: 30, fontWeight: "900", color: c.accent }}>{sec(sp?.moment_to_clip)}</P>
        <P dim style={{ fontSize: 12 }}>{L("из них чистая обработка после конца клипа:", "of which processing after the clip ends:")} {sec(sp?.after_moment_end)}</P>
      </View>
      {rows.map(([k, v]) => (
        <View key={k} style={s.row}><P dim style={{ fontSize: 13, flex: 1 }}>{k}</P><P style={{ fontSize: 13, fontWeight: "700" }}>{v}</P></View>
      ))}
      <P dim style={{ fontSize: 11 }}>{L("Все замеры пишутся в файл", "Every measurement is saved to")} data/timings.csv{sp?.cpu_count ? ` · ${sp.cpu_count} ${L("ядер ПК", "CPU cores")}` : ""}</P>
    </View>
  );
}

type Section = "profile" | "accounts" | "author" | "look" | "lang" | "notify" | "privacy" | "invite" | "wish" | "help" | "legal" | "streamers";

// Пульсирующая красная точка «в эфире»
function LiveDot({ on }: { on: boolean }) {
  const a = React.useRef(new Animated.Value(1)).current;
  useEffect(() => {
    if (!on) return;
    const loop = Animated.loop(Animated.sequence([
      Animated.timing(a, { toValue: 0.25, duration: 700, useNativeDriver: Platform.OS !== "web" }),
      Animated.timing(a, { toValue: 1, duration: 700, useNativeDriver: Platform.OS !== "web" }),
    ]));
    loop.start();
    return () => loop.stop();
  }, [on]);
  return <Animated.View style={{ width: 9, height: 9, borderRadius: 5, backgroundColor: on ? "#FF3B30" : c.dim, opacity: on ? a : 0.5 }} />;
}

const plural = (n: number, one: string, few: string, many: string) => {
  const m10 = n % 10, m100 = n % 100;
  return m10 === 1 && m100 !== 11 ? one : m10 >= 2 && m10 <= 4 && (m100 < 10 || m100 >= 20) ? few : many;
};

// Строка списка настроек: цветной значок слева, как в Telegram
function Row({ icon, color, title, value, onPress, first }: { icon: IconName; color: string; title: string; value?: string; onPress: () => void; first?: boolean }) {
  return (
    <Pressable onPress={onPress} style={({ pressed }) => [{ flexDirection: "row", alignItems: "center", gap: 12, paddingVertical: 11, paddingHorizontal: 14, opacity: pressed ? 0.6 : 1 }]}>
      <View style={{ width: 32, height: 32, borderRadius: 9, backgroundColor: color, alignItems: "center", justifyContent: "center" }}>
        <Icon name={icon} size={18} color="#fff" />
      </View>
      <View style={{ flex: 1, flexDirection: "row", alignItems: "center", gap: 8, paddingBottom: 0, borderTopWidth: first ? 0 : 0 }}>
        <P style={{ flex: 1, fontWeight: "600" }} numberOfLines={1}>{title}</P>
        {value ? <P dim style={{ fontSize: 13, maxWidth: 150 }} numberOfLines={1}>{value}</P> : null}
        <Icon name="chevron-forward" size={18} color={c.dim} />
      </View>
    </Pressable>
  );
}

function Group({ title, children }: { title?: string; children: React.ReactNode }) {
  const items = React.Children.toArray(children);
  return (
    <View style={{ gap: 6 }}>
      {title ? <P dim style={{ fontSize: 12, fontWeight: "700", letterSpacing: 0.6, marginLeft: 6 }}>{title.toUpperCase()}</P> : null}
      <View style={[s.card, { padding: 0, overflow: "hidden" }]}>
        {items.map((x, i) => (
          <View key={i}>
            {i ? <View style={{ position: "absolute", top: 0, left: 58, right: 0, height: 1, backgroundColor: c.line }} /> : null}
            {x}
          </View>
        ))}
      </View>
    </View>
  );
}

function Toggle({ title, sub, value, onChange }: { title: string; sub?: string; value: boolean; onChange: (v: boolean) => void }) {
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: 12, paddingVertical: 12, paddingHorizontal: 14 }}>
      <View style={{ flex: 1 }}>
        <P style={{ fontWeight: "600" }}>{title}</P>
        {sub ? <P dim style={{ fontSize: 12, marginTop: 2 }}>{sub}</P> : null}
      </View>
      <Switch value={value} onValueChange={onChange} trackColor={{ true: c.accent, false: c.raised }} thumbColor="#fff" />
    </View>
  );
}

// Отдельный экран раздела: заголовок со стрелкой назад
function Sub({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  return (
    <View style={{ flex: 1, backgroundColor: c.bg }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 8, paddingHorizontal: 12, paddingTop: Platform.OS === "web" ? 12 : 52, paddingBottom: 10, borderBottomWidth: 1, borderBottomColor: c.line }}>
        <Pressable onPress={onClose} hitSlop={12} style={{ padding: 4 }}><Icon name="chevron-back" size={26} color={c.fg} /></Pressable>
        <H1 style={{ fontSize: 20, marginBottom: 0 }}>{title}</H1>
      </View>
      <ScrollView contentContainerStyle={{ padding: 16, gap: 14, paddingBottom: 48 }} keyboardShouldPersistTaps="handled">{children}</ScrollView>
    </View>
  );
}

function Avatar({ me, size }: { me: Me; size: number }) {
  const st = getSettings();
  const name = st.nickname || me.name || me.email || "H";
  if (st.avatar) return <Image source={{ uri: st.avatar }} style={{ width: size, height: size, borderRadius: size / 2, borderWidth: 3, borderColor: c.bg }} />;
  return (
    <View style={{ width: size, height: size, borderRadius: size / 2, backgroundColor: c.accent, alignItems: "center", justifyContent: "center", borderWidth: 3, borderColor: c.bg }}>
      <P style={{ color: c.onAccent, fontWeight: "900", fontSize: size * 0.42 }}>{name.trim()[0]?.toUpperCase() ?? "H"}</P>
    </View>
  );
}

// Баннер за аватаркой: готовые картинки или своё фото
const BANNERS: Record<string, number> = {
  p1: require("../../assets/welcome/1.jpg"), p2: require("../../assets/welcome/2.jpg"), p3: require("../../assets/welcome/3.jpg"),
};
function Banner({ height, onPress }: { height: number; onPress?: () => void }) {
  const b = getSettings().banner ?? "accent";
  const src = BANNERS[b] ?? (b !== "accent" ? { uri: b } : null);
  return (
    <Pressable onPress={onPress} style={{ height, borderRadius: 22, backgroundColor: c.accent, overflow: "hidden" }}>
      {src ? <Image source={src as any} resizeMode="cover" style={{ position: "absolute", width: "100%", height: "100%" }} /> : (
        <>
          <View style={{ position: "absolute", width: 220, height: 220, borderRadius: 110, backgroundColor: "rgba(255,255,255,0.18)", right: -60, top: -110 }} />
          <View style={{ position: "absolute", width: 160, height: 160, borderRadius: 80, backgroundColor: "rgba(0,0,0,0.16)", left: -40, bottom: -90 }} />
        </>
      )}
      {onPress ? (
        <View style={{ position: "absolute", left: 12, top: 12, width: 32, height: 32, borderRadius: 16, backgroundColor: "rgba(0,0,0,0.35)", alignItems: "center", justifyContent: "center" }}>
          <Icon name="camera-outline" size={17} color="#fff" />
        </View>
      ) : null}
    </Pressable>
  );
}

const DEF_NOTIFY = { clips: true, live: true, telegram: true, news: false, sound: true };
const DEF_PRIVACY = { topClippers: true, publicProfile: true, showChannels: false };
const DEF_DATA: NonNullable<Settings["data"]> = { quality: "auto", wifiOnly: false, autoplay: true };

const FAQ = (): [string, string][] => [
  [L("Как HypeCut находит моменты?", "How does HypeCut find moments?"),
   L("Следит за эфиром: всплеск чата, громкий звук, зрители пишут !clip. Каждый момент получает оценку из 100.", "It watches the stream: chat spikes, loud audio, viewers typing !clip. Every moment gets a score out of 100.")],
  [L("Почему клипов нет?", "Why are there no clips?"),
   L("Стример должен быть в эфире, а на тарифе Free есть лимит клипов за стрим. Не хочешь ждать: открой эфир и нажми ✂️ КЛИП.", "The streamer must be live, and Free has a clip limit per stream. Don't want to wait: open the stream and tap ✂️ CLIP.")],
  [L("Можно ли резать чужие стримы?", "Can I clip other people's streams?"),
   L("Клипы приходят только тебе. Публикуя их, соблюдай правила площадок и права стримера.", "Clips come only to you. When you publish them, follow platform rules and the streamer's rights.")],
  [L("Как отменить подписку?", "How do I cancel?"),
   L("В App Store или Google Play в разделе подписок. Тариф работает до конца оплаченного срока.", "In App Store or Google Play subscriptions. The plan works until the end of the paid period.")],
];

export default function Account({ me, onLogout, onTelegram, onPlans, onLook }:
  { me: Me; onLogout: () => void; onTelegram: () => void; onPlans: () => void; onLook: () => void }) {
  const until = me.plan_until ? new Date(me.plan_until * 1000).toLocaleDateString(locale()) : "—";
  const days = me.plan_until ? Math.max(0, Math.ceil((me.plan_until - Date.now() / 1000) / 86400)) : 0;
  const u = me.usage;
  const live = me.channels.filter((x) => x.live);
  const hl = hoursLeft(me);
  const [open, setOpen] = useState<Section | null>(null);
  const [, redraw] = useState(0);
  const st = getSettings();
  const notify = { ...DEF_NOTIFY, ...st.notify };
  const privacy = { ...DEF_PRIVACY, ...st.privacy };
  const data = { ...DEF_DATA, ...st.data };
  const [nick, setNick] = useState(st.nickname ?? me.name ?? "");
  const [bio, setBio] = useState(st.bio ?? "");

  async function set(patch: Partial<Settings>) {
    await saveSettings(patch);
    redraw((n) => n + 1);
  }

  function logout() {
    setToken(null).then(onLogout);
  }

  // Apple требует, чтобы аккаунт можно было удалить прямо из приложения
  function deleteAccount() {
    const go = async () => { await api.deleteMe().catch(() => null); logout(); };
    if (Platform.OS === "web") {
      if (globalThis.confirm?.(L("Удалить аккаунт? Каналы и клипы будут удалены. Это нельзя отменить.", "Delete account? Channels and clips will be deleted. This cannot be undone."))) go();
      return;
    }
    Alert.alert(L("Удалить аккаунт?", "Delete account?"), L("Каналы и клипы будут удалены. Это нельзя отменить.", "Your channels and clips will be deleted. This cannot be undone."), [
      { text: L("Отмена", "Cancel"), style: "cancel" },
      { text: L("Удалить", "Delete"), style: "destructive", onPress: go },
    ]);
  }

  async function pickPhoto() {
    try {
      const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ["images"], allowsEditing: true, aspect: [1, 1], quality: 0.5 });
      if (!r.canceled && r.assets[0]) await set({ avatar: r.assets[0].uri });
    } catch {}
  }

  const display = st.nickname || me.name || me.email?.split("@")[0] || L("Стример", "Streamer");
  const handle = me.email ?? (me.provider === "dev" ? L("тестовый аккаунт", "test account") : me.provider);
  const langName = { auto: L("Как в телефоне", "Phone language"), kk: "Қазақша", ru: "Русский", en: "English" }[st.lang];
  const themeName = Object.fromEntries(themeNames())[st.theme];
  const close = () => setOpen(null);

  const platforms: [string, string, string][] = [["twitch", "Twitch", "#9146FF"], ["youtube", "YouTube", "#FF0033"], ["kick", "Kick", "#53FC18"], ["vk", "VK Видео", "#0077FF"], ["tiktok", "TikTok", "#FE2C55"]];

  let sub: React.ReactNode = null;
  if (open === "profile") sub = (
    <Sub title={L("Мой профиль", "My profile", "Менің профилім")} onClose={close}>
      <View style={{ alignItems: "center", gap: 10 }}>
        <Pressable onPress={pickPhoto}><Avatar me={me} size={104} /></Pressable>
        <View style={{ flexDirection: "row", gap: 16 }}>
          <Pressable onPress={pickPhoto}><P style={{ color: c.accent, fontWeight: "700" }}>{L("Сменить фото", "Change photo", "Фотоны ауыстыру")}</P></Pressable>
          {st.avatar ? <Pressable onPress={() => set({ avatar: null })}><P dim style={{ fontWeight: "700" }}>{L("Убрать", "Remove", "Алып тастау")}</P></Pressable> : null}
        </View>
      </View>
      <P dim style={{ fontSize: 13 }}>{L("Баннер", "Banner", "Баннер")}</P>
      <Banner height={110} />
      <View style={{ flexDirection: "row", gap: 8 }}>
        {(["accent", "p1", "p2", "p3"] as const).map((id) => {
          const on = (st.banner ?? "accent") === id;
          return (
            <Pressable key={id} onPress={() => set({ banner: id })} style={{ flex: 1, height: 52, borderRadius: 12, overflow: "hidden", backgroundColor: c.accent,
                                                                         borderWidth: 2, borderColor: on ? c.fg : "transparent" }}>
              {BANNERS[id] ? <Image source={BANNERS[id] as any} style={{ width: "100%", height: "100%" }} /> : null}
            </Pressable>
          );
        })}
        <Pressable onPress={async () => {
          try {
            const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ["images"], allowsEditing: true, aspect: [3, 1], quality: 0.6 });
            if (!r.canceled && r.assets[0]) await set({ banner: r.assets[0].uri });
          } catch {}
        }} style={{ flex: 1, height: 52, borderRadius: 12, backgroundColor: c.raised, alignItems: "center", justifyContent: "center",
                    borderWidth: 2, borderColor: st.banner && !["accent", "p1", "p2", "p3"].includes(st.banner) ? c.fg : "transparent" }}>
          <Icon name="image-outline" size={20} color={c.fg} />
          <P style={{ fontSize: 10, fontWeight: "700" }}>{L("Своё", "Own", "Өзім")}</P>
        </Pressable>
      </View>
      <P dim style={{ fontSize: 13 }}>{L("Имя", "Name", "Аты")}</P>
      <TextInput style={s.input} value={nick} onChangeText={setNick} maxLength={40} placeholder={L("Как тебя зовут", "Your name")} placeholderTextColor={c.dim} />
      <P dim style={{ fontSize: 13 }}>{L("О себе", "About", "Өзім туралы")}</P>
      <TextInput style={[s.input, { height: 80, paddingTop: 10, textAlignVertical: "top" }]} multiline value={bio} onChangeText={setBio} maxLength={150}
                 placeholder={L("Например: клипую CS2 и Dota", "E.g. I clip CS2 and Dota")} placeholderTextColor={c.dim} />
      <Button title={L("Сохранить", "Save", "Сақтау")} onPress={() => set({ nickname: nick.trim() || null, bio: bio.trim() || null }).then(close)} />
      <View style={[s.card, { gap: 10 }]}>
        <View style={s.row}><P dim>{L("Вход", "Sign-in")}</P><P style={{ fontWeight: "600" }}>{handle}</P></View>
        <View style={s.row}><P dim>ID</P><P style={{ fontWeight: "600" }}>#{me.id}</P></View>
      </View>
    </Sub>
  );
  if (open === "accounts") sub = (
    <Sub title={L("Подключённые аккаунты", "Linked accounts", "Қосылған аккаунттар")} onClose={close}>
      <Group title={L("Доставка клипов", "Clip delivery")}>
        <Pressable onPress={onTelegram} style={{ flexDirection: "row", alignItems: "center", gap: 12, padding: 14 }}>
          <View style={{ width: 36, height: 36, borderRadius: 18, backgroundColor: "#29A9EB", alignItems: "center", justifyContent: "center" }}><Icon name="paper-plane" size={18} color="#fff" /></View>
          <View style={{ flex: 1 }}>
            <P style={{ fontWeight: "700" }}>Telegram</P>
            <P dim style={{ fontSize: 12 }}>{me.telegram_linked ? `@${me.telegram_username ?? L("подключён", "connected")}` : L("Клипы будут приходить в @HypeCut_bot", "Clips will arrive in @HypeCut_bot")}</P>
          </View>
          <Tag>{me.telegram_linked ? L("Подключён", "Linked") : L("Подключить", "Connect")}</Tag>
        </Pressable>
      </Group>
      <Group title={L("Площадки и каналы", "Platforms and channels")}>
        {platforms.map(([id, name, color]) => {
          const mine = me.channels.filter((x) => x.platform === id);
          return (
            <View key={id} style={{ flexDirection: "row", alignItems: "center", gap: 12, padding: 14 }}>
              <View style={{ width: 36, height: 36, borderRadius: 18, backgroundColor: color, alignItems: "center", justifyContent: "center" }}>
                <P style={{ color: id === "kick" ? "#000" : "#fff", fontWeight: "900" }}>{name[0]}</P>
              </View>
              <View style={{ flex: 1 }}>
                <P style={{ fontWeight: "700" }}>{name}</P>
                <P dim style={{ fontSize: 12 }} numberOfLines={1}>{mine.length ? mine.map((x) => x.display ?? x.name).join(", ") : L("Каналов пока нет", "No channels yet")}</P>
              </View>
              {mine.some((x) => x.live) ? <Tag>● LIVE</Tag> : null}
            </View>
          );
        })}
      </Group>
      <P dim style={{ fontSize: 12 }}>{L("Вход в свой аккаунт Twitch и YouTube (чтобы публиковать прямо туда) появится позже.", "Signing in to your own Twitch and YouTube (to post there directly) is coming later.")}</P>
    </Sub>
  );
  if (open === "author") sub = (
    <Sub title={L("Панель автора", "Creator dashboard", "Автор панелі")} onClose={close}>
      <View style={{ flexDirection: "row", gap: 8 }}>
        {([[L("сегодня", "today"), u?.clips_today], [L("за 30 дней", "30 days"), u?.clips_month], [L("всего", "total"), u?.clips_total]] as [string, number | undefined][]).map(([k, v]) => (
          <View key={k} style={[s.card, { flex: 1 }]}>
            <P style={{ fontSize: 26, fontWeight: "900", color: c.accent }}>{v ?? 0}</P>
            <P dim style={{ fontSize: 12 }}>{L("клипов", "clips")} {k}</P>
          </View>
        ))}
      </View>
      <View style={[s.card, { gap: 14 }]}>
        {me.plan?.ai_clips != null && <Meter label={L("AI-клипы в этом месяце", "AI clips this month")} used={u?.ai_clips_used ?? 0} limit={me.plan.ai_clips} />}
        <Meter label={L("Каналы", "Channels")} used={u?.channels ?? me.channels.length} limit={me.plan?.channels ?? null} />
        {live.map((x) => (
          <Meter key={x.key} label={`● ${x.display ?? x.name}: ${L("клипы за этот стрим", "clips this stream")}`} used={x.my_clips_stream ?? 0} limit={me.plan?.clips_per_stream ?? null} />
        ))}
        <Meter label={L("Свои клипы за 30 дней", "Own clips in 30 days")} used={u?.my_clips_month ?? 0} limit={null} />
      </View>
      <SpeedCard />
    </Sub>
  );
  if (open === "look") sub = <Sub title={L("Оформление", "Appearance", "Безендіру")} onClose={close}><Look onLook={() => { onLook(); redraw((n) => n + 1); }} /></Sub>;
  if (open === "lang") sub = (
    <Sub title={L("Язык", "Language", "Тіл")} onClose={close}>
      <Group>
        {(["auto", "kk", "ru", "en"] as const).map((id) => (
          <Pressable key={id} onPress={async () => { await saveSettings({ lang: id }); onLook(); redraw((n) => n + 1); }} style={{ flexDirection: "row", alignItems: "center", padding: 14 }}>
            <P style={{ flex: 1, fontWeight: "600" }}>{{ auto: L("Как в телефоне", "Phone language"), kk: "Қазақша", ru: "Русский", en: "English" }[id]}</P>
            {st.lang === id ? <Icon name="checkmark-circle" size={22} color={c.accent} /> : null}
          </Pressable>
        ))}
      </Group>
    </Sub>
  );
  if (open === "notify") sub = (
    <Sub title={L("Уведомления", "Notifications", "Хабарландырулар")} onClose={close}>
      <Group>
        <Toggle title={L("Новые клипы", "New clips")} sub={L("Когда HypeCut нашёл момент", "When HypeCut found a moment")} value={notify.clips} onChange={(v) => set({ notify: { ...notify, clips: v } })} />
        <Toggle title={L("Стример в эфире", "Streamer is live")} value={notify.live} onChange={(v) => set({ notify: { ...notify, live: v } })} />
        <Toggle title={L("Копия в Telegram", "Copy to Telegram")} value={notify.telegram} onChange={(v) => set({ notify: { ...notify, telegram: v } })} />
        <Toggle title={L("Звук", "Sound")} value={notify.sound} onChange={(v) => set({ notify: { ...notify, sound: v } })} />
        <Toggle title={L("Новости HypeCut", "HypeCut news")} sub={L("Новые функции и акции, редко", "New features and offers, rarely")} value={notify.news} onChange={(v) => set({ notify: { ...notify, news: v } })} />
      </Group>
    </Sub>
  );
  if (open === "privacy") sub = (
    <Sub title={L("Конфиденциальность и данные", "Privacy and data", "Құпиялылық")} onClose={close}>
      <Group>
        <Toggle title={L("Открытый профиль", "Public profile")} sub={L("Другие видят твои посты в Сообществе", "Others can see your posts in Community")} value={privacy.publicProfile} onChange={(v) => set({ privacy: { ...privacy, publicProfile: v } })} />
        <Toggle title={L("Участвовать в «Топ клипперов»", "Show me in Top clippers")} value={privacy.topClippers} onChange={(v) => set({ privacy: { ...privacy, topClippers: v } })} />
        <Toggle title={L("Показывать мои каналы", "Show my channels")} value={privacy.showChannels} onChange={(v) => set({ privacy: { ...privacy, showChannels: v } })} />
      </Group>
      <Group><Row icon="document-lock-outline" color="#5E5CE6" title={L("Политика конфиденциальности", "Privacy policy")} onPress={() => Linking.openURL(`${API_URL}/privacy`)} /></Group>
      <P style={{ fontWeight: "800", fontSize: 16, marginTop: 8 }}>{L("Данные и память", "Data and storage", "Деректер және жад")}</P>
      <P dim style={{ fontSize: 13 }}>{L("Качество просмотра", "Playback quality")}</P>
      <Chips items={[{ id: "auto", title: L("Авто", "Auto") }, { id: "720", title: "720p" }, { id: "1080", title: "1080p" }]} value={data.quality}
             onChange={(q) => set({ data: { ...data, quality: q as "auto" | "720" | "1080" } })} />
      <Group>
        <Toggle title={L("Скачивать только по Wi-Fi", "Download on Wi-Fi only")} value={data.wifiOnly} onChange={(v) => set({ data: { ...data, wifiOnly: v } })} />
        <Toggle title={L("Автовоспроизведение превью", "Autoplay previews")} value={data.autoplay} onChange={(v) => set({ data: { ...data, autoplay: v } })} />
      </Group>
      <View style={[s.card, { gap: 8 }]}>
        <P style={{ fontWeight: "700" }}>{L("Где лежат клипы", "Where clips are kept")}</P>
        <P dim style={{ fontSize: 13 }}>{L("Клипы хранятся на сервере 3 дня, любимые ❤️ дольше. Проекты монтажа лежат на этом устройстве.", "Clips are kept on the server for 3 days, favorites ❤️ longer. Edit projects are stored on this device.")}</P>
      </View>
      <P style={{ fontWeight: "800", fontSize: 16, marginTop: 8 }}>{L("Устройства", "Devices", "Құрылғылар")}</P>
      <Group>
        <View style={{ flexDirection: "row", alignItems: "center", gap: 12, padding: 14 }}>
          <Icon name={Platform.OS === "web" ? "desktop-outline" : "phone-portrait-outline"} size={26} color={c.accent} />
          <View style={{ flex: 1 }}>
            <P style={{ fontWeight: "700" }}>{Platform.OS === "web" ? L("Браузер", "Browser") : Platform.OS === "ios" ? "iPhone" : "Android"}</P>
            <P dim style={{ fontSize: 12 }}>{L("Это устройство · в сети", "This device · online")}</P>
          </View>
        </View>
      </Group>
      <Button title={L("Выйти на этом устройстве", "Log out on this device")} kind="outline" onPress={logout} />
    </Sub>
  );
  const inviteLink = `https://t.me/HypeCut_bot?start=ref${me.id}`;
  if (open === "invite") sub = (
    <Sub title={L("Пригласить друга", "Invite a friend", "Досты шақыру")} onClose={close}>
      <View style={[s.card, { alignItems: "center", gap: 10, paddingVertical: 24, borderWidth: 1, borderColor: c.accent }]}>
        <View style={{ width: 64, height: 64, borderRadius: 32, backgroundColor: c.accentDim, alignItems: "center", justifyContent: "center" }}>
          <Icon name="people" size={32} color={c.accent} />
        </View>
        <P style={{ fontWeight: "900", fontSize: 20, textAlign: "center" }}>{L("+10 часов тебе и другу", "+10 hours for you and a friend", "Саған және досыңа +10 сағат")}</P>
        <P dim style={{ textAlign: "center" }}>{L("Друг-стример подключает канал по твоей ссылке, и вы оба получаете 10 часов обработки.",
                                                 "Your streamer friend connects a channel with your link, and you both get 10 processing hours.")}</P>
      </View>
      <View style={[s.card, { flexDirection: "row", alignItems: "center", gap: 10 }]}>
        <P style={{ flex: 1, fontSize: 13 }} numberOfLines={1}>{inviteLink}</P>
      </View>
      <Button icon="share-social-outline" title={L("Поделиться ссылкой", "Share link", "Сілтемемен бөлісу")}
              onPress={() => Share.share({ message: L(`HypeCut сам режет лучшие моменты стрима. Держи +10 часов: ${inviteLink}`, `HypeCut clips the best stream moments by itself. Get +10 hours: ${inviteLink}`) }).catch(() => null)} />
      <P dim style={{ fontSize: 12 }}>{L("В бете часы за приглашения начисляем вручную.", "During beta, invite hours are added manually.")}</P>
    </Sub>
  );
  if (open === "wish") sub = <Sub title={L("Пожелания", "Suggestions", "Ұсыныстар")} onClose={close}><Wish /></Sub>;
  if (open === "help") sub = (
    <Sub title={L("Помощь и вопросы", "Help and FAQ", "Көмек")} onClose={close}>
      {FAQ().map(([q, a]) => (
        <View key={q} style={[s.card, { gap: 6 }]}>
          <P style={{ fontWeight: "700" }}>{q}</P>
          <P dim style={{ fontSize: 14 }}>{a}</P>
        </View>
      ))}
      <Button icon="paper-plane-outline" kind="outline" title={L("Написать в поддержку в Telegram", "Message support in Telegram")} onPress={() => Linking.openURL("https://t.me/HypeCut_bot")} />
    </Sub>
  );

  return (
    <ScrollView contentContainerStyle={{ gap: 18, paddingBottom: 32 }}>
      {/* шапка: обложка, фото, имя */}
      <View>
        <View>
          <Banner height={130} onPress={() => setOpen("profile")} />
          <View style={{ position: "absolute", right: 14, top: 12, flexDirection: "row", gap: 6, alignItems: "center", backgroundColor: "rgba(0,0,0,0.28)", borderRadius: 999, paddingHorizontal: 10, paddingVertical: 4 }}>
            <Icon name="flash" size={13} color="#fff" />
            <P style={{ color: "#fff", fontSize: 12, fontWeight: "800" }}>{me.plan?.title ?? "Free"}</P>
          </View>
        </View>
        <View style={{ flexDirection: "row", alignItems: "flex-start", gap: 12, marginTop: -44, paddingHorizontal: 14 }}>
          <Pressable onPress={() => setOpen("profile")}><Avatar me={me} size={88} /></Pressable>
          <View style={{ flex: 1, marginTop: 50 }}>
            <P style={{ fontSize: 22, fontWeight: "900" }} numberOfLines={1}>{display}</P>
            <P dim style={{ fontSize: 13 }} numberOfLines={1}>{handle}</P>
          </View>
          <Pressable onPress={() => setOpen("profile")} style={{ marginTop: 54, flexDirection: "row", gap: 6, alignItems: "center", backgroundColor: c.raised, borderRadius: 999, paddingHorizontal: 12, paddingVertical: 7 }}>
            <Icon name="create-outline" size={15} color={c.fg} />
            <P style={{ fontSize: 13, fontWeight: "700" }}>{L("Изменить", "Edit", "Өзгерту")}</P>
          </Pressable>
        </View>
        {st.bio ? <P dim style={{ marginTop: 8, paddingHorizontal: 14 }}>{st.bio}</P> : null}
        <View style={{ flexDirection: "row", gap: 8, marginTop: 14 }}>
          {([[me.channels.length, L("каналов", "channels"), false], [u?.clips_month ?? 0, L("клипов за 30 дн.", "clips / 30d"), false],
             [live.length, L("в эфире", "live now"), true]] as [number, string, boolean][]).map(([n, t, isLive]) => (
            <View key={t} style={[s.card, { flex: 1, alignItems: "center", paddingVertical: 10 }]}>
              <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
                {isLive ? <LiveDot on={n > 0} /> : null}
                <P style={{ fontSize: 20, fontWeight: "900", color: isLive && n > 0 ? "#FF3B30" : c.fg }}>{n}</P>
              </View>
              <P dim style={{ fontSize: 11 }}>{t}</P>
            </View>
          ))}
        </View>
      </View>

      {/* тариф */}
      <Pressable onPress={onPlans} style={[s.card, { gap: 10, borderWidth: 1, borderColor: c.accent }]}>
        <View style={s.row}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: 10 }}>
            <View style={{ width: 36, height: 36, borderRadius: 10, backgroundColor: c.accentDim, alignItems: "center", justifyContent: "center" }}><Icon name="diamond-outline" size={20} color={c.accent} /></View>
            <View>
              <P dim style={{ fontSize: 12 }}>{L("Тариф", "Plan", "Тариф")}</P>
              <P style={{ fontSize: 18, fontWeight: "900" }}>{me.plan?.title ?? L("Нет подписки", "No plan")}</P>
            </View>
          </View>
          {me.plan ? <Tag>{days} {L("дн.", "days")}</Tag> : null}
        </View>
        {me.plan?.founder_usd != null && me.plan.price_usd ? (
          <View style={{ flexDirection: "row", alignItems: "center", gap: 6, backgroundColor: c.accentDim, borderRadius: 8, paddingHorizontal: 8, paddingVertical: 5, alignSelf: "flex-start" }}>
            <Icon name="lock-closed" size={12} color={c.accent} />
            <P style={{ fontSize: 12, fontWeight: "700", color: c.accent }}>
              {L(`Цена основателя $${me.plan.founder_usd} зафиксирована`, `Founder price $${me.plan.founder_usd} locked`, `Негізін қалаушы бағасы $${me.plan.founder_usd}`)}
            </P>
          </View>
        ) : null}
        {hl && (() => {
          // полоска заполняется по мере траты; жёлтая, когда осталось 5 ч и меньше, красная, когда часы кончились
          const out = hl.left <= 0, low = !out && hl.left <= 5;
          const color = out ? c.danger : low ? "#FFB020" : c.accent;
          const used = String(Math.round(hl.used * 10) / 10).replace(".", ",");
          return (
            <View style={{ gap: 6 }}>
              <View style={s.row}>
                <P dim style={{ fontSize: 13 }}>{L("Часы обработки · использовано", "Processing hours · used", "Өңдеу сағаты · жұмсалды")}</P>
                <P style={{ fontSize: 13, fontWeight: "800", color: out || low ? color : c.fg }}>{used} / {hl.total} {L("ч", "h")}</P>
              </View>
              <View style={{ height: 8, borderRadius: 4, backgroundColor: c.raised, overflow: "hidden" }}>
                <View style={{ height: 8, width: `${Math.min(100, (hl.used / hl.total) * 100)}%`, backgroundColor: color }} />
              </View>
              <P dim style={{ fontSize: 12 }}>{out ? L("Часы закончились: новые видео ждут в очереди", "Out of hours: new videos are waiting")
                : L(`Осталось ${String(hl.left).replace(".", ",")} ч`, `${hl.left} h left`, `${hl.left} сағ қалды`)}</P>
              {(out || low) && (
                <View style={{ flexDirection: "row", gap: 8 }}>
                  <Button style={{ flex: 1, height: 40 }} kind="outline" title={L("+ Часы", "+ Hours", "+ Сағат")} onPress={onPlans} />
                  <Button style={{ flex: 1, height: 40 }} icon="rocket-outline" title={L("Улучшить", "Upgrade", "Жақсарту")} onPress={onPlans} />
                </View>
              )}
            </View>
          );
        })()}
        <View style={s.row}>
          <P dim style={{ fontSize: 12 }}>{me.plan ? `${me.plan.height >= 1440 ? "2K" : `${me.plan.height}p`}${me.plan.watermark ? ` · ${L("водяной знак", "watermark")}` : ""} · ${L("до", "until")} ${until}` : ""}</P>
          <P style={{ color: c.accent, fontWeight: "800", fontSize: 13 }}>{L("Все тарифы", "All plans", "Барлық тарифтер")} ›</P>
        </View>
      </Pressable>

      <Group title={L("Аккаунт", "Account", "Аккаунт")}>
        <Row icon="person" color="#0A84FF" title={L("Мой профиль", "My profile", "Менің профилім")} value={display} onPress={() => setOpen("profile")} />
        <Row icon="link" color="#29A9EB" title={L("Подключённые аккаунты", "Linked accounts", "Қосылған аккаунттар")} value={me.telegram_linked ? "Telegram ✓" : undefined} onPress={() => setOpen("accounts")} />
        <Row icon="stats-chart" color="#FF9F0A" title={L("Панель автора", "Creator dashboard", "Автор панелі")}
             value={`${u?.clips_total ?? 0} ${L(plural(u?.clips_total ?? 0, "клип", "клипа", "клипов"), "clips")} · ${live.length ? L("в эфире", "live") : L("статистика", "stats")}`} onPress={() => setOpen("author")} />
        <Row icon="diamond" color="#30D158" title={L("Подписка и тариф", "Subscription", "Жазылым")} value={me.plan?.title} onPress={onPlans} />
      </Group>

      <Group title={L("Настройки", "Settings", "Баптаулар")}>
        <Row icon="color-palette" color="#BF5AF2" title={L("Оформление", "Appearance", "Безендіру")} value={themeName} onPress={() => setOpen("look")} />
        <Row icon="language" color="#5E5CE6" title={L("Язык", "Language", "Тіл")} value={langName} onPress={() => setOpen("lang")} />
        <Row icon="notifications" color="#FF453A" title={L("Уведомления", "Notifications", "Хабарландырулар")} onPress={() => setOpen("notify")} />
        <Row icon="lock-closed" color="#8E8E93" title={L("Конфиденциальность и данные", "Privacy and data", "Құпиялылық")} onPress={() => setOpen("privacy")} />
      </Group>

      <Group title={L("Ещё", "More", "Тағы")}>
        <Row icon="person-add" color="#FF375F" title={L("Пригласить друга", "Invite a friend", "Досты шақыру")} value={L("+10 часов", "+10 hours", "+10 сағат")} onPress={() => setOpen("invite")} />
        <Row icon="bulb" color="#FFD60A" title={L("Пожелания", "Suggestions", "Ұсыныстар")} onPress={() => setOpen("wish")} />
        <Row icon="help-circle" color="#0A84FF" title={L("Помощь и вопросы", "Help and FAQ", "Көмек")} onPress={() => setOpen("help")} />
        <Row icon="videocam" color="#9146FF" title={L("Для стримеров", "For streamers", "Стримерлерге")} onPress={() => setOpen("streamers")} />
        <Row icon="document-text" color="#636366" title={L("Правила и юридическая информация", "Terms and legal", "Ережелер")} onPress={() => setOpen("legal")} />
      </Group>

      <View style={{ gap: 4 }}>
        <Button title={L("Выйти", "Log out", "Шығу")} kind="outline" onPress={logout} />
        <Pressable onPress={deleteAccount} hitSlop={8} style={{ alignSelf: "center", marginTop: 14, padding: 4 }}>
          <P style={{ color: c.danger, fontSize: 13, fontWeight: "600" }}>{L("Удалить аккаунт", "Delete account", "Аккаунтты жою")}</P>
        </Pressable>
      </View>
      <P dim style={{ fontSize: 12, textAlign: "center" }}>{L("HypeCut нарезает моменты. Публикуй клипы, соблюдая права стримеров.", "HypeCut cuts the moments. Publish clips respecting streamers' rights.", "HypeCut сәттерді қияды. Клиптерді стримерлердің құқығын сақтап жарияла.")}</P>
      <P dim style={{ fontSize: 12, textAlign: "center" }}>{L("Версия", "Version", "Нұсқа")} {APP_VERSION}</P>

      <Modal visible={!!sub} animationType="slide" onRequestClose={close}>{sub}</Modal>
      <Modal visible={open === "legal" || open === "streamers"} animationType="slide" onRequestClose={close}>
        {(open === "legal" || open === "streamers") && <Trust start={open === "legal" ? "rules" : "streamers"} onClose={close} />}
      </Modal>
    </ScrollView>
  );
}

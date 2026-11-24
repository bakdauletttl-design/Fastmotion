// Эфир прямо в приложении: смотришь стрим и жмёшь «Клип», когда случилось что-то яркое
import { useVideoPlayer, VideoView } from "expo-video";
import React, { useEffect, useState } from "react";
import { ActivityIndicator, Linking, Modal, Platform, Pressable, Text, View } from "react-native";
import { api, Channel, Clip, LiveInfo, Me } from "../api";
import { L } from "../i18n";
import { Button, c, Chips, Frame, Icon, P, s } from "../ui";
import Editor from "./Editor";

function Stream({ url }: { url: string }) {
  const player = useVideoPlayer(url, (p) => p.play());
  useEffect(() => () => player.pause(), [player]);
  return (
    <>
      <VideoView player={player} style={{ flex: 1 }} contentFit="contain" nativeControls />
      <CutButton player={player} />
    </>
  );
}

/** Плеер самого Twitch: в браузере на ПК наш поток (HLS) Chrome не играет, а этот играет всегда, если стример в эфире. */
function TwitchEmbed({ name }: { name: string }) {
  const host = typeof window !== "undefined" ? window.location.hostname : "localhost";
  const src = `https://player.twitch.tv/?channel=${encodeURIComponent(name)}&parent=${encodeURIComponent(host)}&muted=false&autoplay=true`;
  return React.createElement("iframe", { src, allowFullScreen: true, allow: "autoplay; fullscreen",
                                         style: { border: 0, width: "100%", height: "100%" } });
}

// кнопка живёт рядом с плеером: ей нужно знать, насколько плеер отстаёт от эфира
let cutHandler: ((behind: number) => void) | null = null;
function CutButton({ player }: { player: { currentOffsetFromLive: number | null } }) {
  return (
    <Pressable onPress={() => cutHandler?.(player.currentOffsetFromLive ?? 0)}
               style={({ pressed }) => ({ position: "absolute", right: 12, bottom: 12, width: 64, height: 64, borderRadius: 32,
                                          backgroundColor: c.fg, alignItems: "center", justifyContent: "center", opacity: pressed ? 0.7 : 1 })}>
      <Icon name="cut-outline" size={22} color={c.bg} />
      <Text style={{ color: c.bg, fontWeight: "700", fontSize: 11 }}>{L("КЛИП", "CLIP")}</Text>
    </Pressable>
  );
}

export default function Live({ channel, me, onClose }: { channel: Channel; me: Me | null; onClose: () => void }) {
  const [info, setInfo] = useState<LiveInfo | null>(null);
  const [seconds, setSeconds] = useState("30");
  const [cutting, setCutting] = useState(false);
  const [made, setMade] = useState<Clip[]>([]);
  const [edit, setEdit] = useState<Clip | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [playing, setPlaying] = useState(true); // «Стоп» у плеера: выключить видео, не закрывая экран
  const web = Platform.OS === "web";
  const embed = web && channel.platform === "twitch";
  const name = channel.display ?? channel.name.replace(/^@/, "");

  useEffect(() => {
    api.live(channel.key).then(setInfo).catch(() => setInfo({ live: false, max_seconds: 60, playlist: null, url: channel.url }));
  }, [channel.key]);

  cutHandler = async (behind: number) => {
    if (cutting) return;
    setCutting(true);
    setErr(null);
    try {
      const clip = await api.cut(channel.key, Number(seconds), behind);
      setMade((m) => [clip, ...m]);
      setEdit(clip); // сразу в монтаж: обрезать, вертикаль, субтитры
    } catch (e: any) {
      setErr(String(e?.message ?? e));
    } finally {
      setCutting(false);
    }
  };

  const lengths = [15, 30, 60, 90, 120].filter((x) => !info || x <= info.max_seconds);

  return (
    <View style={{ flex: 1, backgroundColor: c.bg }}><Frame max={680}>
    <View style={{ flex: 1, paddingTop: web ? 16 : 60, paddingHorizontal: 20, paddingBottom: 32 }}>
      <View style={[s.row, { marginBottom: 12 }]}>
        <View style={{ flex: 1 }}>
          <P style={{ fontWeight: "600", fontSize: 20 }} numberOfLines={1}>{name}</P>
          <P style={{ color: channel.live ? c.danger : c.dim, fontSize: 12 }}>{channel.live ? "● LIVE · " : ""}{channel.platform_title}</P>
        </View>
        <Pressable hitSlop={8} onPress={() => setPlaying((v) => !v)} style={{ flexDirection: "row", alignItems: "center", gap: 6, marginRight: 14 }}>
          <Icon name={playing ? "stop" : "play"} size={16} color={c.fg} />
          <P style={{ fontSize: 14 }}>{playing ? L("Выключить видео", "Video off", "Видеоны өшіру") : L("Включить видео", "Video on", "Видеоны қосу")}</P>
        </Pressable>
        <Button title={L("Закрыть", "Close")} kind="text" onPress={onClose} />
      </View>

      <View style={{ aspectRatio: 16 / 9, borderRadius: 12, overflow: "hidden", backgroundColor: "#000", justifyContent: "center" }}>
        {!info ? <ActivityIndicator color={c.dim} />
          : !playing ? (
            <Pressable onPress={() => setPlaying(true)} style={{ flex: 1, alignItems: "center", justifyContent: "center", gap: 8 }}>
              <Icon name="play" size={34} color={c.fg} />
              <P dim>{L("Видео выключено", "Video stopped", "Видео өшірілді")}</P>
            </Pressable>
          )
          : embed && (channel.on_air || channel.live || info.live) ? (
            <>
              <TwitchEmbed name={channel.name.replace(/^@/, "")} />
              {info.live && <CutButton player={{ currentOffsetFromLive: 0 }} />}
            </>
          )
          : info.playlist ? <Stream url={info.playlist} />
          : (
            <View style={{ padding: 18, gap: 12 }}>
              <P>{channel.on_air || channel.live
                ? L("Стример в эфире, но HypeCut ещё не пишет его.", "The streamer is live, but HypeCut is not recording yet.")
                : L("Стример сейчас не в эфире.", "The streamer is offline.")}</P>
              {channel.rec_text ? <P dim style={{ fontSize: 13 }}>{channel.rec_text}</P> : null}
              <Button kind="outline" title={L("Открыть канал", "Open channel")} onPress={() => Linking.openURL(info.url)} />
            </View>
          )}
        {cutting && (
          <View style={{ position: "absolute", left: 0, right: 0, top: 0, bottom: 0, backgroundColor: "rgba(0,0,0,0.6)",
                         alignItems: "center", justifyContent: "center", gap: 8 }}>
            <ActivityIndicator color={c.accent} size="large" />
            <P>{L("Режу клип…", "Cutting the clip…")}</P>
          </View>
        )}
      </View>

      <View style={{ flexDirection: "row", alignItems: "center", gap: 8, marginTop: 12 }}>
        <View style={{ width: 7, height: 7, borderRadius: 4, backgroundColor: info?.live ? c.danger : c.dim }} />
        <P dim style={{ fontSize: 13, flex: 1 }}>
          {info?.live ? L("HypeCut пишет эфир: кнопка КЛИП вырежет последние секунды", "HypeCut is recording: CLIP cuts the last seconds")
                      : channel.rec_text ?? L("HypeCut пока не пишет этот эфир", "HypeCut is not recording this stream yet")}
        </P>
      </View>
      {err && <P style={{ color: c.danger, fontSize: 13, marginTop: 8 }}>{err}</P>}
      {embed && playing && (
        <Pressable onPress={() => Linking.openURL(info?.url ?? `https://twitch.tv/${channel.name.replace(/^@/, "")}`)} style={{ marginTop: 8 }}>
          <P dim style={{ fontSize: 13, textDecorationLine: "underline" }}>
            {L("Видео не показывается? Открыть эфир на Twitch", "Video not showing? Open the stream on Twitch", "Видео көрінбей ме? Twitch-те ашу")}
          </P>
        </Pressable>
      )}

      <View style={{ gap: 10, marginTop: 16 }}>
        <P dim style={{ fontSize: 13 }}>{L("Сколько секунд до нажатия взять в клип", "How many seconds before the tap to keep")}</P>
        <Chips items={lengths.map((x) => ({ id: String(x), title: `${x} ${L("сек", "s")}` }))} value={seconds} onChange={setSeconds} />
        <P dim style={{ fontSize: 12 }}>
          {L("Жми ✂️ КЛИП, когда случилось что-то яркое. Автоклипы при этом тоже продолжают приходить.",
             "Tap ✂️ CLIP when something great happens. Auto clips keep coming too.")}
        </P>
      </View>

      {made.length > 0 && (
        <View style={[s.card, { marginTop: 14, gap: 6 }]}>
          <P style={{ fontWeight: "700" }}>{L("Твои клипы с этого эфира", "Your clips from this stream")}</P>
          {made.map((x) => (
            <Pressable key={x.id} onPress={() => setEdit(x)} style={[s.row, { paddingVertical: 6 }]}>
              <P numberOfLines={1} style={{ flex: 1 }}>{x.title ?? name}</P>
              <P dim style={{ fontWeight: "600" }}>{L("Монтаж", "Edit")} ›</P>
            </Pressable>
          ))}
        </View>
      )}

      <Modal visible={!!edit} animationType="slide" onRequestClose={() => setEdit(null)}>
        {edit && <Editor clip={edit} me={me} onClose={() => setEdit(null)} />}
      </Modal>
    </View>
    </Frame></View>
  );
}

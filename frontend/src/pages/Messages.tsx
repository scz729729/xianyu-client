import { useCallback, useEffect, useRef, useState } from "react";
import { Alert, Avatar, Badge, Button, Card, Empty, Input, List, Space, Spin, Switch, Tag, Tooltip, Typography, message } from "antd";
import { ReloadOutlined } from "@ant-design/icons";
import * as api from "../services/api";
import ItemImage from "../components/ItemImage";
import { useImStore } from "../stores/imStore";

const fmt = (t?: number | null) => (t ? new Date(t > 1e12 ? t : t * 1000).toLocaleString() : "");

function stateTag(s: api.WatchStatus | null) {
  if (!s || !s.running) return s?.state === "error" ? <Tag color="error">已停止</Tag> : <Tag>未监听</Tag>;
  if (s.state === "connected") return <Tag color="success"><Badge status="processing" /> 实时监听中</Tag>;
  if (s.state === "backoff") return <Tag color="warning">重连中（第 {s.reconnects} 次）</Tag>;
  return <Tag color="processing">连接中</Tag>;
}

export default function MessagesPage() {
  const [chats, setChats] = useState<api.Chat[]>([]);
  const [chatsLoading, setChatsLoading] = useState(false);
  const [chatsErr, setChatsErr] = useState<string | null>(null);
  const [active, setActive] = useState<api.Chat | null>(null);
  const [msgs, setMsgs] = useState<api.ChatMessage[]>([]);
  const [before, setBefore] = useState<string | null>(null);
  const [hasMore, setHasMore] = useState(false);
  const [histLoading, setHistLoading] = useState(false);
  const [histErr, setHistErr] = useState<string | null>(null);
  const [toggling, setToggling] = useState(false);
  const { status, events, notifyEnabled, setNotify, setStatus } = useImStore();
  const mounted = useRef(true);
  const reqId = useRef(0);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const loadChats = useCallback(async () => {
    setChatsLoading(true);
    setChatsErr(null);
    try {
      const r = await api.listChats(50);
      if (!mounted.current) return;
      if (r.ok && r.data) setChats(r.data.chats);
      else setChatsErr(r.error || "加载会话失败");
    } catch (e) {
      if (mounted.current) setChatsErr(api.getErrorMessage(e));
    } finally {
      if (mounted.current) setChatsLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadChats();
  }, [loadChats]);

  const loadHistory = async (chat: api.Chat, cursor: string | null) => {
    const id = ++reqId.current;
    setHistLoading(true);
    setHistErr(null);
    try {
      const r = await api.chatHistory(chat.cid, cursor);
      if (!mounted.current || id !== reqId.current) return;
      if (r.ok && r.data) {
        setMsgs((old) => (cursor ? [...r.data!.messages, ...old] : r.data!.messages));
        setHasMore(r.data.has_more);
        setBefore(r.data.next_before);
      } else setHistErr(r.error || "加载聊天记录失败");
    } catch (e) {
      if (mounted.current && id === reqId.current) setHistErr(api.getErrorMessage(e));
    } finally {
      if (mounted.current && id === reqId.current) setHistLoading(false);
    }
  };

  const open = (c: api.Chat) => {
    if (active?.cid === c.cid) return;
    setActive(c);
    setMsgs([]);
    setBefore(null);
    setHasMore(false);
    void loadHistory(c, null);
  };

  // live events -> list preview + open pane
  // Start from the store's current seq: events received before this page mounted
  // are already reflected in the freshly loaded chat list (else unread double-counts).
  const lastSeen = useRef(useImStore.getState().seq);
  useEffect(() => {
    const fresh = events.filter((e) => e.seq > lastSeen.current && e.event === "message");
    if (events.length) lastSeen.current = Math.max(lastSeen.current, events[events.length - 1].seq);
    if (!fresh.length) return;
    setChats((old) => {
      const list = [...old];
      for (const e of fresh) {
        const i = list.findIndex((c) => c.cid === e.cid);
        const ts = Math.round(e.received_at * 1000);
        if (i >= 0) {
          const c = { ...list[i], last_msg: e.text || "[新消息]", last_ts: ts, unread: (list[i].unread || 0) + (e.is_me ? 0 : 1) };
          list.splice(i, 1);
          list.unshift(c);
        } else {
          list.unshift({ cid: e.cid, peer_nick: e.send_user_name || "", peer_user_id: e.send_user_id || "", avatar: "",
            item_id: "", item_title: "", item_image: "", last_msg: e.text || "", last_ts: ts, unread: 1, session_type: 1 });
        }
      }
      return list;
    });
    if (active) {
      const mine = fresh.filter((e) => e.cid === active.cid);
      if (mine.length)
        setMsgs((old) => [...old, ...mine.map((e) => ({
          message_id: `live-${e.seq}`, sender: (e.is_me ? "me" : "peer") as "me" | "peer", sender_id: e.send_user_id || "",
          sender_name: e.send_user_name || "", time: Math.round(e.received_at * 1000), type: "text" as const,
          text: e.text || "", images: [] }))]);
    }
  }, [events, active]);

  const toggleWatch = async (on: boolean) => {
    setToggling(true);
    try {
      const r = on ? await api.watchStart() : await api.watchStop();
      if (r.ok && r.data) setStatus(r.data);
      else message.error(r.error || "操作失败");
    } catch (e) {
      message.error(api.getErrorMessage(e));
    } finally {
      setToggling(false);
    }
  };

  return (
    <Card
      className="page-card"
      title={<Space>消息（只读）{stateTag(status)}</Space>}
      extra={
        <Space>
          <Tooltip title="后台常驻 WebSocket 接收新消息（不会自动回复）">
            <span>实时接收 <Switch loading={toggling} checked={!!status?.running} onChange={(v) => void toggleWatch(v)} /></span>
          </Tooltip>
          <span>系统通知 <Switch size="small" checked={notifyEnabled} onChange={setNotify} /></span>
        </Space>
      }
      styles={{ body: { padding: 0 } }}
    >
      {status?.error ? <Alert type={status.running ? "warning" : "error"} showIcon banner message={status.error} /> : null}
      <div style={{ display: "flex", height: "calc(100vh - 190px)", minHeight: 420 }}>
        <div style={{ width: 300, borderRight: "1px solid #f0f0f0", overflow: "auto" }}>
          <div style={{ padding: 8, display: "flex", justifyContent: "space-between" }}>
            <Typography.Text strong>会话</Typography.Text>
            <Button size="small" icon={<ReloadOutlined />} loading={chatsLoading} onClick={() => void loadChats()}>刷新</Button>
          </div>
          {chatsErr ? <Alert type="error" showIcon style={{ margin: 8 }} message={chatsErr} /> : null}
          <List
            loading={chatsLoading && !chats.length}
            dataSource={chats}
            locale={{ emptyText: <Empty description="暂无会话" /> }}
            renderItem={(c) => (
              <List.Item
                onClick={() => open(c)}
                style={{ cursor: "pointer", padding: "8px 12px", background: active?.cid === c.cid ? "#fff7e6" : undefined }}
              >
                <List.Item.Meta
                  avatar={<Badge count={c.unread} size="small"><Avatar src={c.avatar || undefined}>{(c.peer_nick || "?").slice(0, 1)}</Avatar></Badge>}
                  title={<Space size={4}><span>{c.peer_nick || c.cid}</span></Space>}
                  description={
                    <div>
                      <Typography.Text type="secondary" ellipsis style={{ width: 200, display: "block" }}>{c.last_msg || "-"}</Typography.Text>
                      <Typography.Text type="secondary" style={{ fontSize: 11 }}>{fmt(c.last_ts)}</Typography.Text>
                    </div>
                  }
                />
                {c.item_image ? <ItemImage url={c.item_image} /> : null}
              </List.Item>
            )}
          />
        </div>
        <div style={{ flex: 1, display: "flex", flexDirection: "column" }}>
          {!active ? (
            <Empty style={{ marginTop: 120 }} description="选择左侧会话查看聊天记录" />
          ) : (
            <>
              <div style={{ padding: "8px 16px", borderBottom: "1px solid #f0f0f0" }}>
                <Typography.Text strong>{active.peer_nick || active.cid}</Typography.Text>
                {active.item_title ? <Typography.Text type="secondary"> · {active.item_title}</Typography.Text> : null}
              </div>
              <div style={{ flex: 1, overflow: "auto", padding: 16, background: "#fafafa" }}>
                {hasMore ? (
                  <div style={{ textAlign: "center", marginBottom: 8 }}>
                    <Button size="small" loading={histLoading} onClick={() => void loadHistory(active, before)}>加载更早消息</Button>
                  </div>
                ) : null}
                {histErr ? <Alert type="error" showIcon message={histErr} style={{ marginBottom: 8 }} /> : null}
                {histLoading && !msgs.length ? <Spin style={{ display: "block", marginTop: 60 }} /> : null}
                {msgs.map((m) => (
                  <div key={m.message_id} style={{ display: "flex", justifyContent: m.type === "system" ? "center" : m.sender === "me" ? "flex-end" : "flex-start", marginBottom: 10 }}>
                    {m.type === "system" ? (
                      <Typography.Text type="secondary" style={{ fontSize: 12 }}>{m.text} {fmt(m.time)}</Typography.Text>
                    ) : (
                      <div style={{ maxWidth: "70%" }}>
                        <div style={{ fontSize: 11, color: "#999", textAlign: m.sender === "me" ? "right" : "left" }}>
                          {m.sender === "me" ? "我" : m.sender_name || "对方"} · {fmt(m.time)}
                        </div>
                        <div style={{ background: m.sender === "me" ? "#ffe7ba" : "#fff", border: "1px solid #f0f0f0", borderRadius: 8, padding: "6px 10px", whiteSpace: "pre-wrap", wordBreak: "break-word" }}>
                          {m.type === "image" && m.images.length ? (
                            <Space wrap>{m.images.map((u) => <ItemImage key={u} url={u} />)}</Space>
                          ) : m.type === "card" ? (
                            <Tag color="blue">卡片</Tag>
                          ) : null}
                          {m.type !== "image" ? m.text : null}
                        </div>
                      </div>
                    )}
                  </div>
                ))}
              </div>
              <div style={{ padding: 8, borderTop: "1px solid #f0f0f0" }}>
                <Input disabled placeholder="暂不支持发送（本客户端只读）" />
              </div>
            </>
          )}
        </div>
      </div>
    </Card>
  );
}

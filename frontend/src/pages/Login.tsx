import { decodeNick } from "../services/nick";
import { useEffect, useRef, useState } from "react";
import {
  Card,
  Button,
  Input,
  Space,
  Typography,
  Upload,
  message,
  Descriptions,
  Alert,
  Divider,
  Modal,
} from "antd";
import { UploadOutlined } from "@ant-design/icons";
import * as api from "../services/api";
import { useAppStore } from "../stores/appStore";

export default function LoginPage() {
  const { auth, refreshAll } = useAppStore();
  const [cookie, setCookie] = useState("");
  const [loading, setLoading] = useState(false);

  const [qrState, setQrState] = useState<api.QrTask | null>(null);
  const pollRef = useRef<number | null>(null);
  const mountedRef = useRef(true);
  const busyRef = useRef(false); // guards against double clicks / duplicate tasks
  const [starting, setStarting] = useState(false);

  const stopPoll = () => {
    if (pollRef.current) window.clearTimeout(pollRef.current);
    pollRef.current = null;
  };

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      stopPoll();
    };
  }, []);

  const showError = (text: string) => {
    Modal.error({
      title: "操作失败",
      width: 640,
      content: (
        <Typography.Paragraph copyable style={{ whiteSpace: "pre-wrap", wordBreak: "break-all" }}>
          {text}
        </Typography.Paragraph>
      ),
    });
  };

  const finish = (err?: string) => {
    stopPoll();
    busyRef.current = false;
    if (!mountedRef.current) return;
    setQrState(null);
    if (err) showError(err);
  };

  // Sequential polling (setTimeout chain): never more than one request in
  // flight; transient network errors back off up to 5 tries, then stop.
  const poll = (taskId: string, failures = 0) => {
    pollRef.current = window.setTimeout(async () => {
      if (!mountedRef.current) return;
      try {
        const r = await api.getQrLogin(taskId);
        if (!mountedRef.current) return;
        if (!r.ok || !r.data) return finish(r.error || "查询扫码任务失败");
        setQrState(r.data);
        if (r.data.status === "success") {
          finish();
          message.success("扫码登录成功");
          await refreshAll();
        } else if (r.data.status === "failed") {
          finish(r.data.error || "扫码登录失败（无错误信息，请查看运行日志）");
        } else {
          poll(taskId, 0);
        }
      } catch (e) {
        if (failures >= 4) return finish(api.getErrorMessage(e));
        poll(taskId, failures + 1);
      }
    }, failures === 0 ? 1500 : Math.min(1500 * 2 ** failures, 15000));
  };

  const startQr = async () => {
    if (busyRef.current) return;
    busyRef.current = true;
    stopPoll();
    setStarting(true);
    try {
      const res = await api.startQrLogin(180);
      if (!res.ok || !res.data) return finish(res.error || JSON.stringify(res));
      if (!mountedRef.current) return;
      setQrState(res.data);
      poll(res.data.task_id);
    } catch (e) {
      finish(api.getErrorMessage(e));
    } finally {
      if (mountedRef.current) setStarting(false);
    }
  };

  const run = async (fn: () => Promise<api.ApiResult>) => {
    setLoading(true);
    try {
      const res = await fn();
      if (res.ok) {
        message.success("登录态已导入");
        await refreshAll();
      } else {
        const parts = [res.error, res.hint].filter(Boolean);
        showError(parts.join(" — ") || `后端返回异常：${JSON.stringify(res).slice(0, 500)}`);
      }
    } catch (e) {
      showError(api.getErrorMessage(e));
    } finally {
      setLoading(false);
    }
  };

  return (
    <Card className="page-card" title="登录 / Cookie 导入">
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 16 }}
        message="Cookie 复用 goofish-cli 默认路径 ~/.goofish-cli/cookies.json，不会另建冲突方案。"
      />

      <Descriptions bordered size="small" column={1} style={{ marginBottom: 16 }}>
        <Descriptions.Item label="状态">
          {auth?.logged_in ? "已登录" : "未登录"}
        </Descriptions.Item>
        <Descriptions.Item label="unb">{auth?.unb || "-"}</Descriptions.Item>
        <Descriptions.Item label="昵称">
          {decodeNick(auth?.nick || auth?.tracknick) || "-"}
        </Descriptions.Item>
        <Descriptions.Item label="有效性">{auth?.valid ? "有效" : "未知/无效"}</Descriptions.Item>
        <Descriptions.Item label="Cookie 路径">{auth?.cookie_path || "-"}</Descriptions.Item>
        {auth?.error ? (
          <Descriptions.Item label="备注">
            <Typography.Text type="danger">{auth.error}</Typography.Text>
          </Descriptions.Item>
        ) : null}
      </Descriptions>

      <Typography.Title level={5}>粘贴 Cookie 字符串</Typography.Title>
      <Input.TextArea
        rows={4}
        placeholder="unb=...; _m_h5_tk=...; ..."
        value={cookie}
        onChange={(e) => setCookie(e.target.value)}
      />
      <Space style={{ marginTop: 12 }} wrap>
        <Button
          type="primary"
          loading={loading}
          disabled={!cookie.trim()}
          onClick={() => run(() => api.loginWithCookie(cookie.trim()))}
        >
          导入 Cookie 字符串
        </Button>
        <Upload
          accept=".json,application/json"
          showUploadList={false}
          beforeUpload={(file) => {
            void run(() => api.loginUpload(file));
            return false;
          }}
        >
          <Button icon={<UploadOutlined />} loading={loading}>
            上传 cookies.json
          </Button>
        </Upload>
        <Button loading={loading} onClick={() => run(() => api.loginFromBrowser())}>
          从本机浏览器导入
        </Button>
      </Space>

      <Divider />
      <Typography.Title level={5}>扫码登录</Typography.Title>
      <Typography.Paragraph type="secondary">
        点击后会拉起本机 <Typography.Text strong>Google Chrome</Typography.Text>{" "}
        窗口显示二维码，请用闲鱼 App 扫码并在手机上确认（最长约 180s）。需已安装
        Google Chrome；桌面安装包已内置 Playwright 驱动（不附带完整 Chromium）。
      </Typography.Paragraph>
      <Alert
        type="warning"
        showIcon
        style={{ marginBottom: 12 }}
        message="未安装 Chrome 时扫码会失败；也可改用上方 Cookie / 浏览器导入。"
      />
      {qrState?.status === "pending" ? (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 12 }}
          message="请在弹出的 Chrome 窗口用闲鱼 App 扫码"
          description={`当前阶段：${qrState.stage || "进行中"}`}
        />
      ) : null}
      <Button loading={starting || qrState?.status === "pending"} disabled={starting || qrState?.status === "pending"} onClick={() => void startQr()}>
        开始扫码登录
      </Button>
    </Card>
  );
}

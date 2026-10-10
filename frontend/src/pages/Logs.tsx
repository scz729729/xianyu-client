import { useCallback, useEffect, useState } from "react";
import {
  Card,
  Table,
  Button,
  Space,
  Tag,
  Descriptions,
  message,
  Popconfirm,
} from "antd";
import { ReloadOutlined } from "@ant-design/icons";
import * as api from "../services/api";
import { useAppStore } from "../stores/appStore";

type LogRow = {
  id: number;
  created_at: string;
  action: string;
  params_summary: string;
  success: boolean;
  error?: string;
};

export default function LogsPage() {
  const [rows, setRows] = useState<LogRow[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(false);
  const { guard, refreshGuard, refreshAll } = useAppStore();

  const load = useCallback(async (p = page) => {
    setLoading(true);
    try {
      const res = await api.getLogs(p, 50);
      if (res.ok && res.data) {
        const data = res.data as { items: LogRow[]; total: number };
        setRows(data.items || []);
        setTotal(data.total || 0);
      }
      await refreshGuard();
    } catch (e) {
      message.error(api.getErrorMessage(e));
    } finally {
      setLoading(false);
    }
  }, [page, refreshGuard]);

  useEffect(() => {
    void load(page);
  }, [load, page]);

  const onResetGuard = async () => {
    try {
      const res = await api.resetGuard();
      if (res.ok) {
        message.success("已重置熔断");
        await refreshAll();
        await load(page);
      } else {
        message.error(res.error || "失败");
      }
    } catch (e) {
      message.error(api.getErrorMessage(e));
    }
  };

  return (
    <>
      <Card
        className="page-card"
        title="护栏状态"
        extra={
          <Popconfirm title="确认手动解除本机熔断？" onConfirm={() => void onResetGuard()}>
            <Button danger size="small">
              重置熔断
            </Button>
          </Popconfirm>
        }
      >
        <Descriptions size="small" column={2} bordered>
          <Descriptions.Item label="熔断">
            {guard?.circuit_open ? (
              <Tag color="error">开启 · 剩余 {guard.circuit_remaining_seconds}s</Tag>
            ) : (
              <Tag color="success">关闭</Tag>
            )}
          </Descriptions.Item>
          <Descriptions.Item label="写剩余">
            {guard?.write_remaining ?? "-"} / {guard?.write_rpm ?? "-"}
          </Descriptions.Item>
          <Descriptions.Item label="媒体剩余">
            {guard?.media_remaining ?? "-"} / {guard?.media_rpm ?? "-"}
          </Descriptions.Item>
        </Descriptions>
      </Card>

      <Card
        className="page-card"
        title="操作日志"
        extra={
          <Button icon={<ReloadOutlined />} onClick={() => void load(page)} loading={loading}>
            刷新
          </Button>
        }
      >
        <Table
          rowKey="id"
          loading={loading}
          dataSource={rows}
          pagination={{
            current: page,
            total,
            pageSize: 50,
            onChange: (p) => setPage(p),
          }}
          columns={[
            { title: "时间", dataIndex: "created_at", width: 180 },
            { title: "动作", dataIndex: "action", width: 140 },
            {
              title: "结果",
              dataIndex: "success",
              width: 80,
              render: (ok: boolean) =>
                ok ? <Tag color="success">成功</Tag> : <Tag color="error">失败</Tag>,
            },
            { title: "参数摘要", dataIndex: "params_summary", ellipsis: true },
            { title: "错误", dataIndex: "error", ellipsis: true },
          ]}
        />
        <Space style={{ marginTop: 8 }}>
          <span className="muted">日志保存在 ~/.xianyu-client/logs.db</span>
        </Space>
      </Card>
    </>
  );
}

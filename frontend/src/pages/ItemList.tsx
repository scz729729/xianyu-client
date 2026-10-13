import { useCallback, useEffect, useState } from "react";
import { Card, Table, Button, Popconfirm, Space, message, Image, Tag } from "antd";
import { ReloadOutlined } from "@ant-design/icons";
import { useNavigate } from "react-router-dom";
import * as api from "../services/api";
import { useAppStore } from "../stores/appStore";

const PLACEHOLDER =
  "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='48' height='48'><rect width='48' height='48' fill='%23f0f0f0'/><text x='24' y='29' font-size='10' text-anchor='middle' fill='%23999'>无图</text></svg>";

function normalizeUrl(u?: string) {
  if (!u) return "";
  if (u.startsWith("//")) return "https:" + u;
  if (u.startsWith("http://")) return "https://" + u.slice(7);
  return u;
}

// Direct load first (no Referer, alicdn hotlink check); on error fall back to
// the backend proxy, then to a placeholder.
function ItemImage({ url }: { url?: string }) {
  const direct = normalizeUrl(url);
  const [src, setSrc] = useState(direct || PLACEHOLDER);
  const [stage, setStage] = useState(0);
  useEffect(() => {
    setSrc(direct || PLACEHOLDER);
    setStage(0);
  }, [direct]);
  return (
    <Image
      src={src}
      width={48}
      height={48}
      style={{ objectFit: "cover" }}
      referrerPolicy="no-referrer"
      fallback={PLACEHOLDER}
      preview={direct ? { src } : false}
      onError={() => {
        if (stage === 0 && direct) {
          setStage(1);
          setSrc(`${api.API_BASE}/api/media/proxy?url=${encodeURIComponent(direct)}`);
        } else {
          setStage(2);
          setSrc(PLACEHOLDER);
        }
      }}
    />
  );
}

type Item = {
  item_id: string;
  title: string;
  price: string;
  status: string;
  image_url?: string;
  tags?: string[];
  on_sale?: boolean;
};

export default function ItemListPage() {
  const [items, setItems] = useState<Item[]>([]);
  const [loading, setLoading] = useState(false);
  const { refreshGuard } = useAppStore();
  const nav = useNavigate();

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.listItems(50);
      if (res.ok && res.data) {
        const data = res.data as { items: Item[] };
        setItems(data.items || []);
      } else {
        message.error(res.error || "加载失败");
      }
    } catch (e) {
      message.error(api.getErrorMessage(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const onDelete = async (id: string) => {
    try {
      const res = await api.deleteItem(id);
      if (res.ok) {
        message.success("已下架");
        await Promise.all([load(), refreshGuard()]);
      } else {
        message.error(res.error || "下架失败");
      }
    } catch (e) {
      message.error(api.getErrorMessage(e));
    }
  };

  return (
    <Card
      className="page-card"
      title="我的商品"
      extra={
        <Space>
          <Button icon={<ReloadOutlined />} onClick={() => void load()} loading={loading}>
            刷新
          </Button>
          <Button type="primary" onClick={() => nav("/publish")}>
            去发布
          </Button>
        </Space>
      }
    >
      <Table
        rowKey="item_id"
        loading={loading}
        dataSource={items}
        pagination={{ pageSize: 20 }}
        columns={[
          {
            title: "图",
            dataIndex: "image_url",
            width: 72,
            render: (url: string) => <ItemImage url={url} />,
          },
          { title: "标题", dataIndex: "title", ellipsis: true },
          { title: "价格", dataIndex: "price", width: 100 },
          {
            title: "状态",
            dataIndex: "status",
            width: 90,
            render: (s: string) => <Tag color={s === "在售" ? "green" : s === "已下架" ? "default" : "orange"}>{s}</Tag>,
          },
          { title: "ID", dataIndex: "item_id", width: 140, ellipsis: true },
          {
            title: "操作",
            width: 100,
            render: (_: unknown, row: Item) =>
              (row.on_sale ?? row.status === "在售") ? (
              <Popconfirm
                title="确认下架该商品？"
                description="写操作受 goofish-cli 限流/熔断保护"
                onConfirm={() => void onDelete(row.item_id)}
              >
                <Button danger size="small">
                  下架
                </Button>
              </Popconfirm>
              ) : (
                <span style={{ color: "#999" }}>—</span>
              ),
          },
        ]}
      />
    </Card>
  );
}

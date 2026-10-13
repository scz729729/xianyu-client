import { useEffect, useRef, useState } from "react";
import { Alert, Button, Card, Form, Input, InputNumber, Select, Space, Switch, Table, Tag, Typography, message } from "antd";
import { SearchOutlined } from "@ant-design/icons";
import * as api from "../services/api";
import ItemImage from "../components/ItemImage";

type Row = api.SearchItem;

export default function SearchPage() {
  const [form] = Form.useForm();
  const [running, setRunning] = useState(false);
  const [stage, setStage] = useState("");
  const [result, setResult] = useState<api.SearchResult | null>(null);
  const [warning, setWarning] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const timer = useRef<number | null>(null);
  const mounted = useRef(true);
  const busy = useRef(false);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      if (timer.current) window.clearTimeout(timer.current);
    };
  }, []);

  const done = (err?: string) => {
    if (timer.current) window.clearTimeout(timer.current);
    timer.current = null;
    busy.current = false;
    if (!mounted.current) return;
    setRunning(false);
    if (err) setError(err);
  };

  const poll = (id: string, failures = 0) => {
    timer.current = window.setTimeout(async () => {
      if (!mounted.current) return;
      try {
        const r = await api.getSearch(id);
        if (!mounted.current) return;
        if (!r.ok || !r.data) return done(r.error || "查询搜索任务失败");
        setStage(r.data.stage || "");
        if (r.data.status === "success") {
          setResult(r.data.result || null);
          setWarning(r.data.warning || null);
          done();
        } else if (r.data.status === "failed") {
          done(r.data.error || "搜索失败（请查看运行日志）");
        } else poll(id, 0);
      } catch (e) {
        if (failures >= 4) return done(api.getErrorMessage(e));
        poll(id, failures + 1);
      }
    }, failures === 0 ? 1500 : Math.min(1500 * 2 ** failures, 15000));
  };

  const onSearch = async (v: {
    keyword: string; pages: number; price_min?: number; price_max?: number;
    exclude?: string; sort: string; headless: boolean;
  }) => {
    if (busy.current) return;
    busy.current = true;
    setRunning(true);
    setError(null);
    setWarning(null);
    setStage("提交中");
    try {
      const res = await api.startSearch({
        keyword: v.keyword.trim(),
        pages: v.pages,
        price_min: v.price_min ?? null,
        price_max: v.price_max ?? null,
        exclude: (v.exclude || "").split(/[\s,，]+/).filter(Boolean),
        sort: v.sort,
        headless: v.headless,
      });
      if (!res.ok || !res.data) return done(res.error || "搜索提交失败");
      poll(res.data.task_id);
    } catch (e) {
      done(api.getErrorMessage(e));
    }
  };

  const open = async (url: string) => {
    try {
      if (!(await api.openPath(url))) window.open(url, "_blank", "noopener");
    } catch (e) {
      message.error(api.getErrorMessage(e));
    }
  };

  return (
    <Card className="page-card" title="搜索商品（只读）">
      <Form
        form={form}
        layout="inline"
        initialValues={{ pages: 1, sort: "default", headless: false }}
        onFinish={(v) => void onSearch(v)}
        style={{ rowGap: 12, marginBottom: 16 }}
      >
        <Form.Item name="keyword" rules={[{ required: true, whitespace: true, message: "请输入关键词" }]}>
          <Input placeholder="关键词" style={{ width: 200 }} maxLength={60} allowClear />
        </Form.Item>
        <Form.Item name="price_min"><InputNumber placeholder="最低价" min={0} style={{ width: 100 }} /></Form.Item>
        <Form.Item name="price_max"><InputNumber placeholder="最高价" min={0} style={{ width: 100 }} /></Form.Item>
        <Form.Item name="exclude"><Input placeholder="排除词（空格/逗号分隔）" style={{ width: 200 }} /></Form.Item>
        <Form.Item name="pages" label="页数">
          <Select style={{ width: 70 }} options={[1, 2, 3].map((n) => ({ value: n, label: n }))} />
        </Form.Item>
        <Form.Item name="sort" label="排序">
          <Select style={{ width: 120 }} options={[
            { value: "default", label: "综合" },
            { value: "price_asc", label: "价格↑" },
            { value: "price_desc", label: "价格↓" },
          ]} />
        </Form.Item>
        <Form.Item name="headless" label="后台运行" valuePropName="checked"
          tooltip="不弹出 Chrome 窗口；可能更容易触发风控">
          <Switch />
        </Form.Item>
        <Form.Item>
          <Button type="primary" htmlType="submit" icon={<SearchOutlined />} loading={running} disabled={running}>
            搜索
          </Button>
        </Form.Item>
      </Form>
      {running ? <Alert type="info" showIcon style={{ marginBottom: 12 }} message={`搜索中：${stage || "进行中"}（会打开 Chrome 窗口，请勿关闭）`} /> : null}
      {error ? <Alert type="error" showIcon closable style={{ marginBottom: 12 }} message={error} onClose={() => setError(null)} /> : null}
      {warning ? <Alert type="warning" showIcon style={{ marginBottom: 12 }} message={warning} /> : null}
      {result ? (
        <Typography.Paragraph type="secondary">
          「{result.keyword}」共抓取 {result.total_raw} 条，筛选后 {result.total} 条，已翻 {result.pages_fetched ?? 1} 页
          {result.result_kind === "related_search" ? "（无精确结果，以下为相关推荐）" : ""}
        </Typography.Paragraph>
      ) : null}
      <Table<Row>
        rowKey="item_id"
        size="small"
        dataSource={result?.items || []}
        pagination={{ pageSize: 30 }}
        columns={[
          { title: "图", dataIndex: "image_url", width: 64, render: (u: string) => <ItemImage url={u} /> },
          {
            title: "标题", dataIndex: "title", ellipsis: true,
            render: (t: string, r) => <Typography.Link onClick={() => void open(r.url)}>{t}</Typography.Link>,
          },
          {
            title: "价格", dataIndex: "price", width: 110,
            render: (p: string, r) => (
              <span>
                <Typography.Text strong style={{ color: "#f5222d" }}>{p || "-"}</Typography.Text>
                {r.original_price ? <Typography.Text delete type="secondary" style={{ marginLeft: 4, fontSize: 12 }}>{r.original_price}</Typography.Text> : null}
              </span>
            ),
          },
          { title: "卖家", dataIndex: "seller_nick", width: 120, ellipsis: true },
          { title: "地区", dataIndex: "location", width: 90, ellipsis: true },
          { title: "成色", dataIndex: "condition", width: 80, render: (c?: string) => (c ? <Tag>{c}</Tag> : "-") },
          { title: "发布时间", dataIndex: "publish_time", width: 130, render: (t?: string) => t || "-" },
        ]}
      />
    </Card>
  );
}

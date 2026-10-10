import { useEffect, useState } from "react";
import {
  Card,
  Form,
  Input,
  InputNumber,
  Button,
  Upload,
  message,
  Alert,
  Space,
  Select,
  Popconfirm,
  Typography,
} from "antd";
import { InboxOutlined } from "@ant-design/icons";
import type { UploadFile } from "antd/es/upload/interface";
import * as api from "../services/api";
import { useAppStore } from "../stores/appStore";

export default function PublishPage() {
  const [form] = Form.useForm();
  const [fileList, setFileList] = useState<UploadFile[]>([]);
  const [receipts, setReceipts] = useState<unknown[]>([]);
  const [loading, setLoading] = useState(false);
  const { guard, refreshGuard, auth } = useAppStore();

  useEffect(() => {
    void refreshGuard();
  }, [refreshGuard]);

  const uploadOne = async (file: File) => {
    const res = await api.uploadMedia(file);
    if (!res.ok || !res.data) throw new Error(res.error || "上传失败");
    return res.data;
  };

  const onPublish = async () => {
    if (!auth?.logged_in) {
      message.warning("请先登录");
      return;
    }
    const values = await form.validateFields();
    setLoading(true);
    try {
      let imagesJson = receipts;
      if (fileList.length && receipts.length < fileList.length) {
        // Upload remaining local files first
        const next = [...receipts];
        for (const f of fileList) {
          if (f.originFileObj && !(f as UploadFile & { _done?: boolean })._done) {
            const receipt = await uploadOne(f.originFileObj as File);
            next.push(receipt);
            (f as UploadFile & { _done?: boolean })._done = true;
          }
        }
        imagesJson = next;
        setReceipts(next);
      }
      if (!imagesJson.length) {
        message.error("请至少上传 1 张图片");
        return;
      }
      const res = await api.publishItem({
        title: values.title,
        desc: values.desc,
        price: values.price,
        images_json: JSON.stringify(imagesJson),
        delivery: values.delivery,
      });
      if (res.ok) {
        message.success(`发布成功 item_id=${(res.data as { item_id?: string })?.item_id || ""}`);
        form.resetFields();
        setFileList([]);
        setReceipts([]);
      } else {
        message.error(res.error || "发布失败");
      }
      await refreshGuard();
    } catch (e) {
      message.error(api.getErrorMessage(e));
      await refreshGuard();
    } finally {
      setLoading(false);
    }
  };

  return (
    <Card className="page-card" title="发布商品">
      {guard?.circuit_open ? (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 16 }}
          message={`风控熔断中，剩余 ${guard.circuit_remaining_seconds}s，请勿发布`}
        />
      ) : (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 16 }}
          message={`限流：写操作剩余 ${guard?.write_remaining ?? "-"} / ${guard?.write_rpm ?? "-"}，媒体剩余 ${guard?.media_remaining ?? "-"} / ${guard?.media_rpm ?? "-"}（每 60s）`}
        />
      )}

      <Form
        form={form}
        layout="vertical"
        initialValues={{ delivery: "无需邮寄", price: 1 }}
        style={{ maxWidth: 640 }}
      >
        <Form.Item name="title" label="标题" rules={[{ required: true, message: "必填" }]}>
          <Input maxLength={60} showCount />
        </Form.Item>
        <Form.Item name="desc" label="描述" rules={[{ required: true, message: "必填" }]}>
          <Input.TextArea rows={5} maxLength={2000} showCount />
        </Form.Item>
        <Form.Item name="price" label="价格（元）" rules={[{ required: true }]}>
          <InputNumber min={0} step={0.01} style={{ width: 200 }} />
        </Form.Item>
        <Form.Item name="delivery" label="运费方式">
          <Select
            options={[
              { value: "无需邮寄", label: "无需邮寄" },
              { value: "包邮", label: "包邮" },
              { value: "按距离计费", label: "按距离计费" },
              { value: "一口价", label: "一口价" },
            ]}
          />
        </Form.Item>
        <Form.Item label="图片（1–9 张）" required>
          <Upload.Dragger
            multiple
            listType="picture"
            fileList={fileList}
            accept="image/*"
            beforeUpload={() => false}
            onChange={({ fileList: fl }) => setFileList(fl.slice(0, 9))}
          >
            <p className="ant-upload-drag-icon">
              <InboxOutlined />
            </p>
            <p>点击或拖拽上传，发布时会先走 media/upload</p>
          </Upload.Dragger>
          <Typography.Text type="secondary">已就绪收据：{receipts.length}</Typography.Text>
        </Form.Item>
        <Space>
          <Popconfirm
            title="确认发布？"
            description="写操作受限流与风控保护，失败请先查商品列表勿盲目重试"
            onConfirm={() => void onPublish()}
            disabled={!!guard?.circuit_open}
          >
            <Button type="primary" loading={loading} disabled={!!guard?.circuit_open}>
              发布
            </Button>
          </Popconfirm>
          <Button onClick={() => void refreshGuard()}>刷新限流状态</Button>
        </Space>
      </Form>
    </Card>
  );
}

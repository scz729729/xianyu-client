import { startImPolling, stopImPolling } from "../stores/imStore";
import { decodeNick } from "../services/nick";
import { Layout, Menu, Tag, Space, Typography } from "antd";
import {
  LoginOutlined,
  ShoppingOutlined,
  PlusCircleOutlined,
  SearchOutlined,
  MessageOutlined,
  HistoryOutlined,
} from "@ant-design/icons";
import { Outlet, useLocation, useNavigate } from "react-router-dom";
import { useEffect } from "react";
import { useAppStore } from "../stores/appStore";

const { Header, Sider, Content } = Layout;

const items = [
  { key: "/login", icon: <LoginOutlined />, label: "登录" },
  { key: "/items", icon: <ShoppingOutlined />, label: "商品" },
  { key: "/messages", icon: <MessageOutlined />, label: "消息" },
  { key: "/search", icon: <SearchOutlined />, label: "搜索" },
  { key: "/publish", icon: <PlusCircleOutlined />, label: "发布" },
  { key: "/logs", icon: <HistoryOutlined />, label: "日志" },
];

export default function MainLayout() {
  const nav = useNavigate();
  const loc = useLocation();
  const { auth, guard, refreshAll } = useAppStore();

  useEffect(() => {
    void refreshAll();
  }, [refreshAll]);

  useEffect(() => {
    startImPolling();
    return () => stopImPolling();
  }, []);

  return (
    <Layout style={{ minHeight: "100%" }}>
      <Sider theme="light" width={180} style={{ borderRight: "1px solid #f0f0f0" }}>
        <div style={{ padding: 16, fontWeight: 700, color: "#ff6200" }}>闲鱼客户端</div>
        <Menu
          mode="inline"
          selectedKeys={[loc.pathname]}
          items={items}
          onClick={({ key }) => nav(key)}
        />
      </Sider>
      <Layout>
        <Header
          style={{
            background: "#fff",
            borderBottom: "1px solid #f0f0f0",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            padding: "0 20px",
          }}
        >
          <Typography.Text type="secondary">基于 goofish-cli · 本地桌面工具</Typography.Text>
          <Space>
            {auth?.logged_in ? (
              <Tag color="success">
                已登录 {decodeNick(auth.nick || auth.tracknick) || auth.unb}
                {auth.valid ? "" : "（待校验）"}
              </Tag>
            ) : (
              <Tag color="default">未登录</Tag>
            )}
            {guard?.circuit_open ? (
              <Tag color="error">熔断 {guard.circuit_remaining_seconds}s</Tag>
            ) : (
              <Tag color="processing">写剩余 {guard?.write_remaining ?? "-"}</Tag>
            )}
          </Space>
        </Header>
        <Content>
          <Outlet />
        </Content>
      </Layout>
    </Layout>
  );
}

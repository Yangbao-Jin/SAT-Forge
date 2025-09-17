
// sat-forge-ui/src/App.jsx
import React, { useState, useMemo } from 'react';
import {
  ConfigProvider, App as AntApp, Layout, Typography, Button, Space, message,
  Form, Select, InputNumber, Switch, Table, Tag, Slider, Input
} from 'antd';

const { Header, Content } = Layout;
const { Title, Text } = Typography;
const { TextArea } = Input;

const SUBJECT = [
  { label: 'Reading & Writing', value: 'rw' },
  { label: 'Math', value: 'math' },
  { label: 'Mixed', value: 'mixed' },
];
const QFORMAT = [
  { label: 'Any', value: 'any' },
  { label: 'MCQ', value: 'mcq' },
  { label: 'SPR', value: 'spr' },
];

const RW_DOMAINS = [
  { label: 'Craft & Structure', value: 'craft_structure' },
  { label: 'Information & Ideas', value: 'info_ideas' },
  { label: 'Standard English Conventions', value: 'conventions' },
  { label: 'Expression of Ideas', value: 'expression' },
];
const MATH_DOMAINS = [
  { label: 'Algebra', value: 'algebra' },
  { label: 'Advanced Math', value: 'advanced_math' },
  { label: 'Problem-Solving & Data Analysis', value: 'psda' },
  { label: 'Geometry & Trig', value: 'geometry_trig' },
];

function domainOptionsBySubject(subject) {
  if (subject === 'rw') return RW_DOMAINS;
  if (subject === 'math') return MATH_DOMAINS;
  // mixed → 两边的合集
  return [...RW_DOMAINS, ...MATH_DOMAINS];
}

export default function App() {
  const [form] = Form.useForm();
  const [resp, setResp] = useState(null);
  const [loading, setLoading] = useState(false);
  const [saveToDb, setSaveToDb] = useState(true);

  const currentSubject = Form.useWatch('subject', form);
  const domainOptions = useMemo(() => domainOptionsBySubject(currentSubject || 'mixed'), [currentSubject]);

  async function ping() {
    try {
      const r = await fetch('/api/health');
      const j = await r.json();
      setResp(j);
      message.success('Backend OK');
    } catch (e) {
      message.error(String(e));
    }
  }

  async function generate(values) {
    setLoading(true);
    const payload = {
      subject: values.subject,
      q_format: values.q_format,
      domains: values.domains || [],
      per_type_count: values.per_type_count,
      include_assets: !!values.include_assets,
      difficulty: values.difficulty || [2,4],       // ← range [low, high]
      set_id: values.set_id,
      live: !!values.live,
      user_hint: values.user_hint || '',            // ← 用户指导提示词
      save: saveToDb,                               // ← 一键入库开关
    };
    try {
      const r = await fetch('/api/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const j = await r.json();
      if (!r.ok) throw new Error(j.error || r.statusText);
      setResp(j);
      message.success(`${j.mode === 'live' ? 'GPT generated' : 'Mock generated'}: ${j.items?.length || 0} item(s), set_id=${j.set_id}, saved=${j.saved ?? 0}`);
    } catch (e) {
      message.error(String(e));
    } finally {
      setLoading(false);
    }
  }

  const columns = [
    { title: 'ID', dataIndex: 'id', key: 'id', width: 260, ellipsis: true },
    { title: 'Subject', dataIndex: 'subject', key: 'subject', render: v => <Tag color={v === 'rw' ? 'blue' : 'green'}>{v}</Tag> },
    { title: 'Domain', dataIndex: 'domain', key: 'domain' },
    { title: 'Type', dataIndex: 'q_format', key: 'q_format', render: v => <Tag color={v === 'mcq' ? 'geekblue' : 'purple'}>{v}</Tag> },
    { title: 'Difficulty', dataIndex: 'difficulty', key: 'difficulty', render: v => <Tag color={v >=4 ? 'red' : v===3 ? 'gold' : 'default'}>{v}</Tag> },
    { title: 'Stem', dataIndex: 'question', key: 'question', ellipsis: true },
    { title: 'Choices', key: 'choices', render: (_, r) => r.q_format === 'mcq' ? (r.choices || []).length : '-' },
    { title: 'Has assets', key: 'assets', render: (_, r) => (r.assets?.length ? <Tag color="gold">yes</Tag> : <Tag>no</Tag>) },
  ];

  return (
    <ConfigProvider>
      <AntApp>
        <Layout style={{ minHeight: '100vh' }}>
          <Header style={{ background: '#fff', borderBottom: '1px solid #eee' }}>
            <Space align="center">
              <Title level={4} style={{ margin: 0 }}>SAT-Forge</Title>
              <Tag color="blue">Generator</Tag>
            </Space>
          </Header>
          <Content style={{ padding: 24 }}>
            <Space direction="vertical" size={16} style={{ width: '100%' }}>
              <Space>
                <Button onClick={ping}>Ping Backend</Button>
              </Space>

              <Form
                form={form}
                layout="vertical"
                initialValues={{
                  subject: 'mixed',
                  domains: [],
                  q_format: 'any',
                  per_type_count: 3,
                  include_assets: false,        // 生成更快
                  live: true,                   // 默认用 GPT
                  set_id: `SYN-${Date.now()}`,
                  difficulty: [3, 5],          // 默认偏难
                  user_hint: '',               // 用户可加“更长段落/更复杂结构”等
                }}
                onFinish={generate}
              >
                <Space size={16} wrap>
                  <Form.Item name="subject" label="Subject" style={{ minWidth: 220 }}>
                    <Select options={SUBJECT} />
                  </Form.Item>

                  <Form.Item name="domains" label="Domains (multi)" style={{ minWidth: 320 }}>
                    <Select mode="multiple" allowClear options={domainOptions} placeholder="Select domains (optional)" />
                  </Form.Item>

                  <Form.Item name="q_format" label="Q Type" style={{ minWidth: 160 }}>
                    <Select options={QFORMAT} />
                  </Form.Item>

                  <Form.Item name="per_type_count" label="Per-type" style={{ minWidth: 140 }}>
                    <InputNumber min={1} max={20} />
                  </Form.Item>

                  <Form.Item name="set_id" label="Set ID" style={{ minWidth: 220 }}>
                    <input style={{ padding: 8, border: '1px solid #d9d9d9', borderRadius: 6, width: 220 }} />
                  </Form.Item>

                  <Form.Item name="include_assets" label="Include assets" valuePropName="checked">
                    <Switch />
                  </Form.Item>

                  <Form.Item name="live" label="Use GPT (live)" valuePropName="checked">
                    <Switch />
                  </Form.Item>

                  <div style={{ display: 'flex', flexDirection: 'column' }}>
                    <label style={{ marginBottom: 6 }}>Difficulty range (1–5)</label>
                    <Form.Item name="difficulty" style={{ marginBottom: 0 }}>
                      <Slider range min={1} max={5} marks={{1:'1',2:'2',3:'3',4:'4',5:'5'}} style={{ width: 300 }} />
                    </Form.Item>
                  </div>
                </Space>

                <Form.Item
                  name="user_hint"
                  label="Guidance to the generator (optional)"
                  tooltip="e.g., 'For R&W, passage 150–200 words from a classic novel; for math, emphasize multi-step reasoning with non-round fractions.'"
                >
                  <TextArea rows={3} placeholder="Add any constraints or style hints you want the generator to follow…" />
                </Form.Item>

                <Space align="center" size={16} wrap>
                  <Button type="primary" htmlType="submit" loading={loading}>Generate</Button>
                  <label>
                    Save to DB:
                    <Switch checked={saveToDb} onChange={setSaveToDb} style={{ marginLeft: 8 }} />
                  </label>
                </Space>
              </Form>

              {resp?.items?.length ? (
                <Table size="small" rowKey="id" columns={columns} dataSource={resp.items} pagination={{ pageSize: 10 }} />
              ) : (
                <Text type="secondary">No generated items yet.</Text>
              )}
            </Space>
          </Content>
        </Layout>
      </AntApp>
    </ConfigProvider>
  );
}














/*import React, { useState } from 'react';
import {
  ConfigProvider, App as AntApp, Layout, Typography, Button, Space, message,
  Form, Select, InputNumber, Switch, Table, Tag, Input
} from 'antd';

const { Header, Content } = Layout;
const { Title, Text } = Typography;

const SUBJECT = [
  { label: 'Reading & Writing', value: 'rw' },
  { label: 'Math', value: 'math' },
  { label: 'Mixed', value: 'mixed' },
];
const QFORMAT = [
  { label: 'Any', value: 'any' },
  { label: 'MCQ', value: 'mcq' },
  { label: 'SPR', value: 'spr' },
];

// Domains（与后端一致）
const RW_DOMAINS = [
  { label: 'Craft & Structure', value: 'craft_structure' },
  { label: 'Information & Ideas', value: 'info_ideas' },
  { label: 'Standard English Conventions', value: 'conventions' },
  { label: 'Expression of Ideas', value: 'expression' },
];
const MATH_DOMAINS = [
  { label: 'Algebra', value: 'algebra' },
  { label: 'Advanced Math', value: 'advanced_math' },
  { label: 'Problem-Solving & Data Analysis', value: 'psda' },
  { label: 'Geometry & Trig', value: 'geometry_trig' },
];

export default function App() {
  const [form] = Form.useForm();
  const [resp, setResp] = useState(null);
  const [loading, setLoading] = useState(false);
  const [saveToDb, setSaveToDb] = useState(true); // “Save to DB”总开关

  async function ping() {
    try {
      const r = await fetch('/api/health');
      const j = await r.json();
      setResp(j);
      message.success('Backend OK');
    } catch (e) {
      message.error(String(e));
    }
  }

  async function generate(values) {
    setLoading(true);
    // 统一从表单读值，避免未定义变量
    const v = values || form.getFieldsValue();
    const {
      subject, q_format, per_type_count, set_id, include_assets, live,
      domains = [], difficulty = [2, 4],
    } = v;

    const payload = {
      subject,
      q_format,
      domains,                          // ← 新增传参
      per_type_count,
      include_assets,
      difficulty,
      set_id: (set_id || '').trim() || undefined, // 允许留空走后端自动生成
      live,
      save: true,                       // 始终入库（你也可以改成 saveToDb）
    };

    try {
      const r = await fetch('/api/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const j = await r.json();
      if (!r.ok) throw new Error(j.error || r.statusText);
      setResp(j);
      message.success(`${j.mode === 'live' ? 'GPT generated' : 'Mock generated'}: ${j.items?.length || 0} item(s), set_id=${j.set_id}, saved=${j.saved}`);
    } catch (e) {
      message.error(String(e));
    } finally {
      setLoading(false);
    }
  }

  const columns = [
    { title: 'ID', dataIndex: 'id', key: 'id', width: 260, ellipsis: true },
    { title: 'Subject', dataIndex: 'subject', key: 'subject', render: v => <Tag color={v === 'rw' ? 'blue' : 'green'}>{v}</Tag> },
    { title: 'Domain', dataIndex: 'domain', key: 'domain' },
    { title: 'Type', dataIndex: 'q_format', key: 'q_format', render: v => <Tag color={v === 'mcq' ? 'geekblue' : 'purple'}>{v}</Tag> },
    { title: 'Stem', dataIndex: 'question', key: 'question', ellipsis: true },
    { title: 'Choices', key: 'choices', render: (_, r) => r.q_format === 'mcq' ? (r.choices || []).length : '-' },
    { title: 'Has assets', key: 'assets', render: (_, r) => (r.assets?.length ? <Tag color="gold">yes</Tag> : <Tag>no</Tag>) },
  ];

  // 根据 subject 决定可选域
  const subject = Form.useWatch('subject', form);
  const domainsOptions =
    subject === 'math' ? MATH_DOMAINS :
    subject === 'rw' ? RW_DOMAINS :
    [...RW_DOMAINS, ...MATH_DOMAINS]; // mixed: 显示两组

  // RW 只有 MCQ：当 subject 切到 rw 时强制 q_format=mcq
  const qFormat = Form.useWatch('q_format', form);
  if (subject === 'rw' && qFormat !== 'mcq') {
    form.setFieldsValue({ q_format: 'mcq' });
  }

  return (
    <ConfigProvider>
      <AntApp>
        <Layout style={{ minHeight: '100vh' }}>
          <Header style={{ background: '#fff', borderBottom: '1px solid #eee' }}>
            <Space align="center">
              <Title level={4} style={{ margin: 0 }}>SAT-Forge</Title>
              <Tag color="blue">Generator</Tag>
            </Space>
          </Header>
          <Content style={{ padding: 24 }}>
            <Space direction="vertical" size={16} style={{ width: '100%' }}>
              <Space>
                <Button onClick={ping}>Ping Backend</Button>
              </Space>

              <Form
                form={form}
                layout="inline"
                initialValues={{
                  subject: 'mixed',
                  q_format: 'any',
                  per_type_count: 3,
                  include_assets: false,
                  live: true,
                  set_id: '',              // 留空 → 后端自动生成
                  domains: [],
                }}
                onFinish={generate}
              >
                <Form.Item name="subject" label="Subject">
                  <Select options={SUBJECT} style={{ width: 180 }} />
                </Form.Item>

                <Form.Item name="q_format" label="Q Type">
                  <Select options={QFORMAT} style={{ width: 140 }} />
                </Form.Item>

                
                <Form.Item name="domains" label="Domains">
                  <Select
                    mode="multiple"
                    allowClear
                    placeholder={subject === 'math' ? 'Math domains' : (subject === 'rw' ? 'R&W domains' : 'Pick domains')}
                    options={domainsOptions}
                    style={{ minWidth: 280 }}
                  />
                </Form.Item>

                <Form.Item name="per_type_count" label="Per-type">
                  <InputNumber min={1} max={20} />
                </Form.Item>

                <Form.Item name="set_id" label="Set ID">
                  <Input placeholder="(leave empty for auto)" style={{ width: 260 }} />
                </Form.Item>

                <Form.Item name="include_assets" label="Include assets" valuePropName="checked">
                  <Switch />
                </Form.Item>

                <Form.Item name="live" label="Use GPT (live)" valuePropName="checked">
                  <Switch />
                </Form.Item>

                <Form.Item>
                  <Button type="primary" htmlType="submit" loading={loading}>Generate</Button>
                </Form.Item>
              </Form>

              {resp?.items?.length ? (
                <Table size="small" rowKey="id" columns={columns} dataSource={resp.items} pagination={{ pageSize: 10 }} />
              ) : (
                <Text type="secondary">No generated items yet.</Text>
              )}

              <label style={{ marginLeft: 12 }}>
                Save to DB:
                <Switch checked={saveToDb} onChange={setSaveToDb} style={{ marginLeft: 8 }} />
              </label>
            </Space>
          </Content>
        </Layout>
      </AntApp>
    </ConfigProvider>
  );
}

*/

/*// sat-forge-ui/src/App.jsx
import React, { useState } from 'react';
import { ConfigProvider, App as AntApp, Layout, Typography, Button, Space, message, Form, Select, InputNumber, Switch, Table, Tag } from 'antd';

const { Header, Content } = Layout;
const { Title, Text } = Typography;

const SUBJECT = [
  { label: 'Reading & Writing', value: 'rw' },
  { label: 'Math', value: 'math' },
  { label: 'Mixed', value: 'mixed' },
];
const QFORMAT = [
  { label: 'Any', value: 'any' },
  { label: 'MCQ', value: 'mcq' },
  { label: 'SPR', value: 'spr' },
];

export default function App() {
  const [form] = Form.useForm();
  const [resp, setResp] = useState(null);
  const [loading, setLoading] = useState(false);
  // 顶部状态
  const [saveToDb, setSaveToDb] = useState(true);

  async function ping() {
    try {
      const r = await fetch('/api/health');
      const j = await r.json();
      setResp(j);
      message.success('Backend OK');
    } catch (e) {
      message.error(String(e));
    }
  }

  async function generate(values) {
    setLoading(true);
    const payload = {
      subject, q_format, domains,
      per_type_count: perType,
      include_assets,
      difficulty,
      set_id,
      live: useLive,
      save: saveToDb,   // ← 必须带
    };
    try {
      const r = await fetch('/api/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
        //body: JSON.stringify(values || {}),
      });
      const j = await r.json();
      if (!r.ok) throw new Error(j.error || r.statusText);
      setResp(j);
      message.success(`${j.mode === 'live' ? 'GPT generated' : 'Mock generated'}: ${j.items?.length || 0} item(s), set_id=${j.set_id}`);
    } catch (e) {
      message.error(String(e));
    } finally {
      setLoading(false);
    }
  }

  const columns = [
    { title: 'ID', dataIndex: 'id', key: 'id', width: 260, ellipsis: true },
    { title: 'Subject', dataIndex: 'subject', key: 'subject', render: v => <Tag color={v === 'rw' ? 'blue' : 'green'}>{v}</Tag> },
    { title: 'Domain', dataIndex: 'domain', key: 'domain' },
    { title: 'Type', dataIndex: 'q_format', key: 'q_format', render: v => <Tag color={v === 'mcq' ? 'geekblue' : 'purple'}>{v}</Tag> },
    { title: 'Stem', dataIndex: 'question', key: 'question', ellipsis: true },
    { title: 'Choices', key: 'choices', render: (_, r) => r.q_format === 'mcq' ? (r.choices || []).length : '-' },
    { title: 'Has assets', key: 'assets', render: (_, r) => (r.assets?.length ? <Tag color="gold">yes</Tag> : <Tag>no</Tag>) },
  ];

  return (
    <ConfigProvider>
      <AntApp>
        <Layout style={{ minHeight: '100vh' }}>
          <Header style={{ background: '#fff', borderBottom: '1px solid #eee' }}>
            <Space align="center">
              <Title level={4} style={{ margin: 0 }}>SAT-Forge</Title>
              <Tag color="blue">Generator</Tag>
            </Space>
          </Header>
          <Content style={{ padding: 24 }}>
            <Space direction="vertical" size={16} style={{ width: '100%' }}>
              <Space>
                <Button onClick={ping}>Ping Backend</Button>
              </Space>

              <Form
                form={form}
                layout="inline"
                initialValues={{
                  subject: 'mixed',
                  q_format: 'any',
                  per_type_count: 3,
                  include_assets: true,
                  live: false,
                  set_id: `SYN-${Date.now()}`
                }}
                onFinish={generate}
              >
                <Form.Item name="subject" label="Subject"><Select options={SUBJECT} style={{ width: 180 }} /></Form.Item>
                <Form.Item name="q_format" label="Q Type"><Select options={QFORMAT} style={{ width: 140 }} /></Form.Item>
                <Form.Item name="per_type_count" label="Per-type"><InputNumber min={1} max={20} /></Form.Item>
                <Form.Item name="set_id" label="Set ID">
                  <input style={{ padding: 8, border: '1px solid #d9d9d9', borderRadius: 6 }} />
                </Form.Item>
                <Form.Item name="include_assets" label="Include assets" valuePropName="checked"><Switch /></Form.Item>
                <Form.Item name="live" label="Use GPT (live)" valuePropName="checked"><Switch /></Form.Item>
                <Form.Item><Button type="primary" htmlType="submit" loading={loading}>Generate</Button></Form.Item>
              </Form>

              {resp?.items?.length ? (
                <Table size="small" rowKey="id" columns={columns} dataSource={resp.items} pagination={{ pageSize: 10 }} />
              ) : (
                <Text type="secondary">No generated items yet.</Text>
              )}
              <label style={{ marginLeft: 12 }}>
                Save to DB:
                <Switch checked={saveToDb} onChange={setSaveToDb} style={{ marginLeft: 8 }} />
              </label>
            </Space>
          </Content>

        </Layout>
      </AntApp>
    </ConfigProvider>
  );
}
*/
/// 后端服务地址。构建时通过 --dart-define=API_BASE_URL=https://api.example.com 指定。
/// Flutter 产物只是客户端，所有数据、鉴权与算法都由 FastAPI 服务提供（4.2 节）。
const String apiBaseUrl = String.fromEnvironment(
  'API_BASE_URL',
  defaultValue: 'http://localhost:8000',
);

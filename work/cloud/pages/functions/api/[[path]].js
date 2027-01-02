// Pages Functions 兜底路由：把所有 /api/* 请求交给同一个 Worker 处理逻辑
import worker from '../_lib/worker.js';

export async function onRequest(context) {
  return worker.fetch(context.request, context.env);
}

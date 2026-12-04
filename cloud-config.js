// WorkBuddy 云配置
//
// endpoint 选择：
// - 本地开发（127.0.0.1 / localhost）：直连云端。本地地址在云端来源白名单内，直连即可。
// - 线上域名（tourismcast.work）：走同源代理 /.cloud，由 Cloudflare Worker 转发到云端。
//   原因：WorkBuddy 云只放行白名单来源，浏览器从线上域名直连会被 403
//   （origin is not allowed）。Worker 在服务端转发时不带浏览器 Origin，因此能通过校验。
//   用同源相对路径的好处：无需额外 DNS 记录，Worker 部署在主站即可用。
//
// 调试：URL 加 ?wbproxy=1 可强制本地也走 /wb-proxy 路径（需先启动 search_proxy.py），
// 用于在本地完整验证「网页 -> 代理 -> 云端」链路，行为与线上一致。
(function () {
  var host = (window.location && window.location.hostname) || '';
  var isLocal = host === '127.0.0.1' || host === 'localhost' || host === '';
  var forceProxy = /[?&]wbproxy=1/.test((window.location && window.location.search) || '');

  var endpoint;
  if (forceProxy) {
    endpoint = '/wb-proxy'; // 本地调试用：经 search_proxy.py 转发
  } else if (isLocal) {
    endpoint = 'https://tourismcast.app.workbuddy.host';
  } else {
    // 同源：Cloudflare Worker 已挂在主站，把 /.cloud/* 转发到云端
    endpoint = window.location.origin;
  }

  window.WORKBUDDY_PUBLIC_CONFIG = {
    endpoint: endpoint,
    publishableKey: 'wbpk_0oFfuXuP1eF25JTusBONu6_aDhYeMPxvVG4C9ClzxN3I05woSWyK4V1'
  };
})();

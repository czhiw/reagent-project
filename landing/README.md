# Reagent 官网落地页 —— 部署说明

产物：

| 文件 | 说明 | 放到服务器哪里 |
|---|---|---|
| `reagent.html` | 落地页（单文件，含样式） | 网站**根目录**（与 `index.html` 同级） |
| `downloads/Reagent-Setup-0.10.3-x64.exe` | 安装包（503.3 MB） | 网站根目录下的 `downloads/` |

最终访问地址：`https://www.ydscan.net/reagent.html`

---

## 1. 上传

```
网站根目录/
├── index.html
├── reagent.html            ← 新增
├── downloads/              ← 新增目录
│   └── Reagent-Setup-0.10.3-x64.exe
├── css/  images/  js/      ← 复用现有资源（页面已引用）
```

页面复用站点现有资源，**无需新增 CSS/JS 文件**：

- `./css/modern-variables.css`、`modern-reset.css`、`modern-components.css`
- `./js/modern-effects.js`（导航栏滚动效果、移动端菜单、回到顶部）
- `./images/hxlogo.png`、`favicon.ico`

所以 `reagent.html` 必须放在根目录，放在子目录里需要相应修改相对路径。

## 2. 服务器配置

**.exe 下载 404 或下载后打不开**，通常是 MIME 类型问题：

- IIS：添加 MIME 类型 `.exe → application/octet-stream`
- Nginx：默认即可；若自定义了 `types`，确认包含 `application/octet-stream exe;`
- 若是对象存储 / CDN（OSS、COS 等）：上传后用其外链替换 `DOWNLOAD_URL`

大文件建议：

```nginx
# 允许大文件下载、断点续传
client_max_body_size 200m;
location /downloads/ {
    add_header Content-Disposition 'attachment';
    add_header Accept-Ranges bytes;
}
```

## 3. 换版本（只改 3 个常量）

`reagent.html` 底部 `<script>` 开头：

```js
var DOWNLOAD_URL = './downloads/Reagent-Setup-0.10.3-x64.exe';
var FILE_SIZE    = '175.3 MB';
var SHA256       = '7F91D41A...9FC8';
```

页面里所有下载按钮、大小文案、校验值都由这三处驱动（`data-download-link` / `data-file-size` / `data-sha256`）。

取校验值：`certutil -hashfile Reagent-Setup-0.10.3-x64.exe SHA256`

## 4. 把入口接到全站导航

目前 `reagent.html` 已在**自己的**导航和页脚里加了「Reagent 智能体工作台」。
要让全站每个页面都能进来，需要在现有页面里各加一条（可批量替换）：

`index.html` / `product-ai.html` / `product-1.html` / `product-2.html` 等：
产品中心下拉里，在最后一项后加入：

```html
<a href="reagent.html" class="dropdown-item">Reagent 智能体工作台</a>
```

页脚「产品中心」栏：

```html
<a href="reagent.html">Reagent 智能体工作台</a>
```

想放到首页更显眼的位置，可在 `<section class="hero-section">` 的按钮组里加：

```html
<a href="reagent.html" class="btn btn-primary">下载 Reagent 智能体工作台</a>
```

## 5. 内容维护要点

- **版本号**出现在 5 处：部署注释里的文件名、Hero 徽标（`WINDOWS 版已发布 · v0.10.3`）、下载卡片（`版本 v0.10.3`）、
  FAQ 里的文件名、底部 `<script>` 的 `DOWNLOAD_URL`。改版本时建议直接全局替换版本号（`0.7.0`）与 SHA256。
- **安装包信息**（大小 / SHA256 / 支持系统 / 是否需要管理员）必须与实际安装包一致，
  页面上的「无需管理员权限」「约 1100 MB 磁盘占用」均来自实际打包参数（v0.10.3：exe 503.3 MB，安装后约 1500 MB）。
- **FAQ** 里提到了 SmartScreen 提示、自签名证书、8787 端口占用，改版安装包后请同步核对。

## 6. 建议（可选）

1. **代码签名**：当前安装包未签名，访客会遇到 SmartScreen 提示。若购买 OV/EV 证书并用
   `signtool` 签名，可把页面顶部「首次运行提示」与 FAQ 第一条删掉或改写。
2. **埋点**：下载按钮已加 `data-download-link` 属性，便于统一加统计代码：

   ```js
   document.querySelectorAll('[data-download-link]').forEach(a =>
     a.addEventListener('click', () => {
       // ga('send', 'event', 'download', 'reagent', VERSION);
     }));
   ```

3. **SEO**：页面已含 `description` / `keywords` / 语义化标题；如需收录，请在
   `sitemap.xml` 中加入 `https://www.ydscan.net/reagent.html`，并在首页加一条内链。

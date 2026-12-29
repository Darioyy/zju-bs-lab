# Swagger UI

接口文档页 `/docs` 用的前端文件，放在本站而不是从 CDN 加载：服务器在国内，jsdelivr 有时打不开，`/docs` 就成了白屏。

- 来源：npm 包 [swagger-ui-dist](https://www.npmjs.com/package/swagger-ui-dist) 5.36.0（`npm pack swagger-ui-dist@5.36.0`），FastAPI 默认引用的也是 5.x
- 许可证：Apache-2.0，原文见同目录 `LICENSE` 和 `NOTICE`；打包进 `swagger-ui-bundle.js` 的第三方库的许可证见 `swagger-ui-bundle.js.LICENSE.txt`
- 只取了用到的几个文件：`swagger-ui-bundle.js`、`swagger-ui.css`、`favicon-32x32.png`，内容没有改动

升级时从新版本的包里换掉这几个文件，并改上面的版本号。

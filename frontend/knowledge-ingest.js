'use strict';
class KnowledgeIngest {
  constructor(options) { Object.assign(this, options); this.busy = false; }
  async submit(input, preview = null) {
    if (this.busy) return;
    const reportError = message => preview ? this.onPreview({error: message}) : this.onStatus(message);
    const files = input.files || (input.file ? [input.file] : []);
    const hasFiles = files.length > 0;
    const batch = files.length > 1;
    const title = input.title.trim(), content = input.content.trim();
    const keywords = [...new Set(input.keywords.split(/[,，\n]/).map(x => x.trim()).filter(Boolean))];
    if (preview && batch) {
      reportError('检索预览每次使用一份文件，请先选择一个章节。');
      return;
    }
    const invalidFile = files.find(file => !/\.(pdf|md|markdown)$/i.test(file.name) || file.size === 0 || file.size > 8 * 1024 * 1024);
    if (invalidFile) {
      reportError(`${invalidFile.name} 未提交。每份文件须为非空 PDF 或 Markdown，且不超过 8 MiB。整本手册可用按章节拆分的 Markdown 导入。`);
      return;
    }
    if ((!title && !hasFiles) || input.title.length > 200 || (!hasFiles && (!content || input.content.length > 100000)) ||
        !['manual', 'faq', 'rule'].includes(input.kind) || keywords.length > 20) {
      reportError('请填写标题（1–200 字符）和正文（1–100000 字符），选择类型，关键词最多 20 个。');
      return;
    }
    this.busy = true; this.onBusy(true);
    if (!preview && !batch) this.onStatus(hasFiles ? '正在提取文件正文并入库，扫描页识别可能需要一些时间…' : '正在提交资料，请勿重复操作…');
    let data, currentFile, completed = 0, added = 0;
    try {
      const editionIDs = input.editionIDs;
      const previewParams = preview ? new URLSearchParams({edition_id: preview.editionID, q: preview.query}) : null;
      if (hasFiles) {
        for (const file of files) {
          currentFile = file;
          if (batch) this.onStatus(`正在处理 ${completed + 1}/${files.length}：${file.name}`);
          const params = new URLSearchParams({filename: file.name, title: batch ? '' : title, kind: input.kind});
          for (const keyword of keywords) params.append('keywords', keyword);
          if (editionIDs?.length === 0) params.set('scope_selected', 'true');
          for (const id of editionIDs || []) params.append('edition_ids', id);
          if (preview) for (const [key, value] of previewParams) params.set(key, value);
          data = await this.request('/api/knowledge/ingest/file' + (preview ? '/preview' : '') + '?' + params, {
            method: 'POST', body: file, headers: {'Content-Type': 'application/octet-stream'},
          });
          completed++;
          if (data.created) added++;
        }
      } else {
        const payload = {title, content, kind: input.kind, keywords};
        if (editionIDs) payload.edition_ids = editionIDs;
        data = await this.request('/api/knowledge/ingest' + (preview ? '/preview?' + previewParams : ''), {
          method: 'POST', body: JSON.stringify(payload),
        });
      }
      if (preview) { this.onPreview(data); return; }
      this.onStatus(batch ? `已处理 ${completed}/${files.length} 份文件，新增 ${added} 份。` :
        data.created ? `已新增资料，生成 ${data.chunks} 个分块。编号：${data.knowledge_id}` :
          `资料已存在，本次未新增。编号：${data.knowledge_id}`);
      this.onSaved(data);
    } catch (error) {
      if (preview) { this.onPreview({error: error.message}); return; }
      if (batch && completed) this.onSaved(data);
      const progress = batch ? `已处理 ${completed}/${files.length} 份，在 ${currentFile?.name || '当前文件'} 处停止。` : '';
      this.onStatus(`${progress}${error.message} 输入已保留。连接中断或超时后请先核对列表，再决定是否重试。`);
    } finally {
      this.busy = false; this.onBusy(false);
    }
  }
}
if (typeof module !== 'undefined') module.exports = {KnowledgeIngest};

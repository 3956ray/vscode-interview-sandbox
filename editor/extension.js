const vscode = require('vscode');
const fs = require('node:fs/promises');

exports.activate = function (context) {
  const report = '/reports/status.txt';
  const status = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left);
  status.command = 'interview.showReport';
  context.subscriptions.push(status, vscode.commands.registerCommand(status.command, async () => {
    const document = await vscode.workspace.openTextDocument(vscode.Uri.file(report));
    await vscode.window.showTextDocument(document, { preview: true });
  }));
  let last = '';
  async function update() {
    try {
      const text = await fs.readFile(report, 'utf8');
      if (text === last) return;
      last = text;
      const [title] = text.split('\n');
      status.text = '$(shield) ' + title;
      status.show();
      if (['发现风险', '检查不完整', '未发现已知风险'].some(prefix => title.startsWith(prefix))) {
        const warn = !title.startsWith('未发现');
        const firstFinding = text.split('\n').find(line => /^(高风险|复核|已知|未覆盖)/.test(line));
        const message = firstFinding ? title + ' · ' + firstFinding : title;
        const choice = warn ? await vscode.window.showWarningMessage(message, '查看报告') :
          await vscode.window.showInformationMessage(message, '查看报告');
        if (choice) await vscode.commands.executeCommand(status.command);
      }
    } catch {
      status.text = '$(shield) 等待扫描报告';
      status.show();
    }
  }
  const timer = setInterval(update, 2500);
  context.subscriptions.push({ dispose: () => clearInterval(timer) });
  update();
};

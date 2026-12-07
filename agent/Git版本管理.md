# 保留最新文件，用Git保存历史

工作区保留每类文件的当前版本。每完成一次修改，就提交一次，旧内容由Git保存，不再复制出一组v1、v2、最终版文件。

已设置两个检查点：`before-latest-cleanup-20261113`保存清理旧迭代前的全部版本，`latest-only-20261113`保存工作区精简后的状态。归类方案与每个删除文件的Git对象编号见本目录的“目录整理”。

保存当前修改：

```powershell
powershell -ExecutionPolicy Bypass -File .\agent\tools\git_checkpoint.ps1 -Message '说明本次修改'
```

查看历史：

```powershell
git log --oneline --decorate -12
git log --oneline -- '从站/激光/twincat测试脚本/MAIN_LaserSingleSlaveTest.TcPOU'
```

恢复某个旧文件到独立的“恢复预览”目录，保留当前文件：

```powershell
python -X utf8 .\agent\tools\restore_git_file.py before-latest-cleanup-20261113 '历史版本/报告文档/docx/研究生中期报告_图表公式规范版.docx'
```

脚本从Git对象读取原始字节，适用于Word、PDF、固件和源代码；恢复预览确认后再替换需要更新的当前文件。预览目录不参与版本提交。

直接将已跟踪文件恢复为某次提交的版本时，先提交当前修改，再执行：

```powershell
git status --short
git restore --source=提交号 -- '需要恢复的相对路径'
```

Git仓库位于工作区根目录的`.git`中；`.gitignore`仅排除构建缓存、渲染缓存和本次一次性辅助资料压缩包，固件、ESI、EEPROM和源代码参与提交。不要删除`.git`。当前只建立本地版本历史，不涉及远端推送。

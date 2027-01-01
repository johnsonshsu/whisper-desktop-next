## 打包安裝程式

- 使用 Inno Setup 7，已手動安裝，不要重新下載或安裝，若發現未安裝才自行下載安裝
- 編譯器：C:\Program Files\Inno Setup 7\ISCC.exe
- 腳本：installer\setup.iss
- 編譯指令：

  ```powershell
  & "C:\Program Files\Inno Setup 7\ISCC.exe" "installer\setup.iss"
  ```

- 執行打包前先詢問我

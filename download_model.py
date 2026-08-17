import argostranslate.package

print("🌐 1. 正在更新套件索引...")
argostranslate.package.update_package_index()

print("🔍 2. 正在尋找中譯英模型...")
available = argostranslate.package.get_available_packages()
pkg = next((p for p in available if p.from_code == "zh" and p.to_code == "en"), None)

if pkg:
    print(f"📥 3. 開始下載模型檔: {pkg} ...")
    download_path = pkg.download()
    print("⚙️ 4. 正在安裝模型...")
    argostranslate.package.install_from_path(download_path)
    print("🎉 5. Argos 中英離線翻譯模型安裝完成！")
else:
    print("❌ 找不到 zh -> en 翻譯套件")
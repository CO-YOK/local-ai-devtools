# -*- coding: utf-8 -*-
"""手工打包 .vsix（OPC zip）：[Content_Types].xml + extension.vsixmanifest + extension/
照搬 pattern-codegen vscode-extension/build_vsix.py"""
import os, sys, io, json, zipfile
from xml.sax.saxutils import escape

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
pkg = json.load(open(os.path.join(HERE, "package.json"), encoding="utf-8"))
OUT = os.path.join(HERE, f"{pkg['name']}-{pkg['version']}.vsix")

CONTENT_TYPES = """<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension=".json" ContentType="application/json"/>
  <Default Extension=".js" ContentType="application/javascript"/>
  <Default Extension=".md" ContentType="text/markdown"/>
  <Default Extension=".vsixmanifest" ContentType="text/xml"/>
</Types>
"""

MANIFEST = f"""<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011" xmlns:d="http://schemas.microsoft.com/developer/vsx-schema-design/2011">
  <Metadata>
    <Identity Id="{escape(pkg['name'])}" Version="{escape(pkg['version'])}" Language="en-US" Publisher="{escape(pkg['publisher'])}"/>
    <DisplayName>{escape(pkg['displayName'])}</DisplayName>
    <Description xml:space="preserve">{escape(pkg['description'])}</Description>
    <Tags>logo,svg,brand,floater,offline</Tags>
    <GalleryFlags>Public</GalleryFlags>
    <Properties>
      <Property Id="Microsoft.VisualStudio.Code.Engine" Value="{escape(pkg['engines']['vscode'])}"/>
      <Property Id="Microsoft.VisualStudio.Code.ExtensionDependencies" Value=""/>
      <Property Id="Microsoft.VisualStudio.Code.ExtensionPack" Value=""/>
      <Property Id="Microsoft.VisualStudio.Code.ExtensionKind" Value="workspace"/>
    </Properties>
  </Metadata>
  <Installation>
    <InstallationTarget Id="Microsoft.VisualStudio.Code"/>
  </Installation>
  <Dependencies/>
  <Assets>
    <Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/>
    <Asset Type="Microsoft.VisualStudio.Code.Readme" Path="extension/README.md" Addressable="true"/>
  </Assets>
</PackageManifest>
"""

with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
    for dep in ("ag-psd","pako","base64-js"):
        z.write(os.path.join(HERE,"node_modules",dep,"LICENSE"),"extension/licenses/"+dep+".md")
    bundle="node_modules/ag-psd/dist/bundle.js"
    z.write(os.path.join(HERE,bundle),"extension/"+bundle)
    z.writestr("[Content_Types].xml", CONTENT_TYPES)
    z.writestr("extension.vsixmanifest", MANIFEST)
    for f in ("package.json", "extension.js", "studio.js", "README.md"):
        z.write(os.path.join(HERE, f), "extension/" + f)

with zipfile.ZipFile(OUT) as z:
    bad = z.testzip()
    print("testzip:", "PASS" if bad is None else f"FAIL {bad}")
    for i in z.infolist():
        print(f"  {i.filename:28s} {i.file_size:6d} bytes")
print("OUT:", OUT, os.path.getsize(OUT), "bytes")

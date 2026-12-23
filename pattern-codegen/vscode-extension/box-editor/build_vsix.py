# -*- coding: utf-8 -*-
"""手工打包 .vsix（本质是 OPC zip）：[Content_Types].xml + extension.vsixmanifest + extension/"""
import io
import json
import os
import sys
import zipfile
from xml.sax.saxutils import escape

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
pkg = json.load(open(os.path.join(HERE, "package.json"), encoding="utf-8"))
OUT = os.path.join(HERE, "%s-%s.vsix" % (pkg["name"], pkg["version"]))

FILES = ["package.json", "extension.js", "host.js", "webview_bridge.js",
         "render_cli.py", "README.md", os.path.join("media", "box_editor.html")]

CONTENT_TYPES = """<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension=".json" ContentType="application/json"/>
  <Default Extension=".js" ContentType="application/javascript"/>
  <Default Extension=".py" ContentType="text/x-python"/>
  <Default Extension=".html" ContentType="text/html"/>
  <Default Extension=".md" ContentType="text/markdown"/>
  <Default Extension=".vsixmanifest" ContentType="text/xml"/>
</Types>
"""

MANIFEST = """<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011" xmlns:d="http://schemas.microsoft.com/developer/vsx-schema-design/2011">
  <Metadata>
    <Identity Id="{name}" Version="{version}" Language="en-US" Publisher="{publisher}"/>
    <DisplayName>{display}</DisplayName>
    <Description xml:space="preserve">{desc}</Description>
    <Tags>box,layout,html,vue,ai</Tags>
    <GalleryFlags>Public</GalleryFlags>
    <Properties>
      <Property Id="Microsoft.VisualStudio.Code.Engine" Value="{engine}"/>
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
""".format(name=escape(pkg["name"]), version=escape(pkg["version"]), publisher=escape(pkg["publisher"]),
           display=escape(pkg["displayName"]), desc=escape(pkg["description"]),
           engine=escape(pkg["engines"]["vscode"]))

with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("[Content_Types].xml", CONTENT_TYPES)
    z.writestr("extension.vsixmanifest", MANIFEST)
    for f in FILES:
        z.write(os.path.join(HERE, f), "extension/" + f.replace(os.sep, "/"))

with zipfile.ZipFile(OUT) as z:
    bad = z.testzip()
    print("testzip:", "PASS" if bad is None else "FAIL %s" % bad)
    for i in z.infolist():
        print("  %-34s %7d bytes" % (i.filename, i.file_size))
print("OUT:", OUT, os.path.getsize(OUT), "bytes")

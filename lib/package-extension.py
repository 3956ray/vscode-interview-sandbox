"""Package the two-file notification extension for VS Code's normal VSIX installer."""
import json
import sys
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED

folder = Path(sys.argv[1])
manifest = json.loads((folder / "package.json").read_text())
root = ET.Element("PackageManifest", xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011", Version="2.0.0")
meta = ET.SubElement(root, "Metadata")
ET.SubElement(meta, "Identity", Language="en-US", Id=manifest["name"], Version=manifest["version"],
              Publisher=manifest["publisher"])
ET.SubElement(meta, "DisplayName").text = manifest["displayName"]
ET.SubElement(meta, "Description").text = "Local interview repository scan notifications"
props = ET.SubElement(meta, "Properties")
ET.SubElement(props, "Property", Id="Microsoft.VisualStudio.Code.Engine", Value=manifest["engines"]["vscode"])
ET.SubElement(ET.SubElement(root, "Installation"), "InstallationTarget", Id="Microsoft.VisualStudio.Code")
ET.SubElement(ET.SubElement(root, "Assets"), "Asset", Type="Microsoft.VisualStudio.Code.Manifest",
              Path="extension/package.json", Addressable="true")
types = ET.Element("Types", xmlns="http://schemas.openxmlformats.org/package/2006/content-types")
for suffix, mime in [("json", "application/json"), ("js", "application/javascript"), ("vsixmanifest", "text/xml")]:
    ET.SubElement(types, "Default", Extension=suffix, ContentType=mime)
with ZipFile(sys.argv[2], "w", ZIP_DEFLATED) as archive:
    archive.writestr("[Content_Types].xml", ET.tostring(types))
    archive.writestr("extension.vsixmanifest", ET.tostring(root))
    for name in ("package.json", "extension.js"):
        archive.write(folder / name, "extension/" + name)

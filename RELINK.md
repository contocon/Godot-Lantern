# Rebuilding Lantern with modified Qt for Python modules

This guide applies to the Windows x64 source distribution of Godot Lantern 0.4.1 Beta, built with CPython 3.13, PyInstaller 6.22.3, PySide6 Essentials 6.12.1 and Shiboken6 6.12.1.

The native Qt and binding libraries live under the portable app's _internal folder. Close the app and use a writable copy to replace compatible libraries and plugins, preserving the directory structure. The Python package initializers are embedded in the executable. To change them, rebuild the executable in a separate directory.

## Prepare a fresh source checkout

Extract the matching Lantern source ZIP. Open PowerShell in the folder containing pyproject.toml and scripts/build.ps1. Use a new virtual environment, keeping the installed app separate.

~~~powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
~~~

## Modify and freeze

The editable sources in the notices under qt-python-mesa/qt-python/ correspond to these package files.

| Notice file | Relative path inside the source checkout |
| --- | --- |
| PySide6-init.py.txt | .venv/Lib/site-packages/PySide6/__init__.py |
| shiboken6-init.py.txt | .venv/Lib/site-packages/shiboken6/__init__.py |

Edit those installed package files as desired or install compatible modified wheels in the new environment. The release uses dynamically loaded Qt libraries. When modifying native components, ensure the Qt plugins and both bindings remain ABI-compatible. Build from the source checkout in a clean work directory to avoid stale caches.

~~~powershell
pwsh -File scripts/build.ps1 -SkipInstall
~~~

The -SkipInstall switch preserves the modified packages. The rebuilt application appears in dist/Godot-Lantern. For a personal copy with the optional game adapter, copy probes/sts2/LanternProbe.dll from the matching original package to the same relative path. The basic rebuild requires no game files. Preserve the third-party notices. A local build may collect additional runtime DLLs from the build machine. Verify origins and redistribution terms independently before distributing your modified package.

## Optional local proof

To check execution of both modified initializers, append the snippet below to the end of each initializer **only in a test environment**. The test uses the existing sys and os imports. It writes an individual marker file to a fresh, writable application directory when the test variable is set.

~~~python
if getattr(sys, "frozen", False) and os.environ.get("LANTERN_RELINK_TEST") == "1":
    with open(os.path.join(os.path.dirname(sys.executable), __name__ + ".verified"), "w", encoding="utf-8") as f:
        f.write("LANTERN_RELINK_OK_" + __name__)
~~~

Rebuild, then run the following in a new PowerShell session from the source checkout.

~~~powershell
$env:LANTERN_RELINK_TEST = "1"
Set-Location dist/Godot-Lantern
.\Godot-Lantern.exe .\examples\beacon\project.godot
~~~

Confirm that Beacon loads and the new PySide6.verified and shiboken6.verified files contain the matching marker strings. Close the test application, quit the test shell, and use a fresh build without test markers for routine use.

## Package a fresh Windows build

Use the matched notices under packaging/windows in this source archive. The included build script stages them and filters out the standalone Microsoft runtime DLLs automatically. The filtered app requires the system x64 Visual C++ v14 runtime. When substituting different components, update the matching notices and corresponding sources as well. The original upstream LICENSE files for the bundled Python runtime and bindings are populated by the build script. The component notices and editable copies are also available in the Windows ZIP.

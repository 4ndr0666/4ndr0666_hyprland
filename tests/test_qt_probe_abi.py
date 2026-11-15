"""Real Qt5/Qt6 oracle for legacy font serialization and proxy unwrapping.

Requires existing Widgets headers/runtime libraries. APPEARANCE_QT_HEADERS can
point to privately extracted headers; no system packages are installed.
"""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

class QtAbi(unittest.TestCase):
    def test_real_qt5_and_qt6_font_and_proxy_contract(self):
        self.assertTrue(shutil.which('g++'), 'A real C++ compiler is required for this gate')
        with tempfile.TemporaryDirectory(prefix='qt-probe-abi-') as temp:
            out = Path(temp)
            source = out / 'test.cpp'
            source.write_text('#define main embedded_probe_main\n#include "' + str(ROOT / 'tools/appearance/qt_probe.cpp') + '"\n#undef main\n' + r'''
int main(int argc, char **argv) {
    QApplication app(argc,argv);
    QJsonObject result;
    const int major = QString::fromLatin1(qVersion()).section('.',0,0).toInt();
    const int normal = major == 5 ? 50 : 400;
    QFont legacy; bool legacyOk = legacy.fromString("Noto Sans,9,-1,5,50,0,0,0,0,0");
    QFont mistaken; bool mistakenOk = mistaken.fromString("Noto Sans,9,-1,5,400,0,0,0,0,0");
    result["qt_version"] = QString::fromLatin1(qVersion());
    result["normal_weight"] = normal;
    result["legacy_weight"] = int(legacy.weight());
    result["mistaken_weight"] = int(mistaken.weight());
    result["serialized_normal"] = legacy.toString();
    auto *base = QStyleFactory::create("Fusion");
    auto *inner = new QProxyStyle(base); inner->setObjectName("qtct-inner");
    auto *outer = new QProxyStyle(inner); outer->setObjectName("qtct-outer");
    result["proxy"] = describeStyle(outer);
    auto *knownBase = QStyleFactory::create("Fusion");
    knownBase->setObjectName("synthetic-base");
    auto *wrapped = new QProxyStyle(knownBase); wrapped->setObjectName("qtct-wrapper");
    result["synthetic_proxy"] = describeStyle(wrapped);
    const bool valid = legacyOk && mistakenOk && int(legacy.weight()) == normal
        && (major != 6 || int(mistaken.weight()) == 900)
        && result["proxy"].toObject()["effective_style"].toString() == "fusion"
        && result["proxy"].toObject()["style_chain"].toArray().size() == 3
        && result["synthetic_proxy"].toObject()["effective_style"].toString() == "synthetic-base";
    result["valid"] = valid;
    const auto raw = QJsonDocument(result).toJson(QJsonDocument::Compact);
    std::fwrite(raw.data(),1,raw.size(),stdout);std::fputc('\n',stdout);
    delete outer; delete wrapped;
    return valid ? 0 : 1;
}
''')
            for version in (5,6):
                with self.subTest(version=version):
                    header_base = os.environ.get('APPEARANCE_QT_HEADERS')
                    if header_base:
                        headers = Path(header_base) / ('qt' + str(version))
                        flags = ['-I'+str(headers/name) for name in ['', 'QtCore','QtGui','QtWidgets']]
                        flags += ['-l:libQt'+str(version)+part+'.so.'+str(version) for part in ['Widgets','Gui','Core']]
                    else:
                        flags = shlex.split(subprocess.check_output(['pkg-config','--cflags','--libs',f'Qt{version}Widgets'],text=True))
                    exe = out / ('probe'+str(version))
                    built = subprocess.run(['g++','-std=c++17','-fPIC',str(source),'-o',str(exe),*flags],capture_output=True,text=True,timeout=60)
                    self.assertEqual(built.returncode,0,built.stderr)
                    env = dict(os.environ, QT_QPA_PLATFORM='offscreen', QT_QPA_PLATFORMTHEME='', QT_STYLE_OVERRIDE='', XDG_CONFIG_HOME=str(out/'config'))
                    tested = subprocess.run([str(exe)],env=env,capture_output=True,text=True,timeout=20)
                    self.assertEqual(tested.returncode,0,tested.stdout+tested.stderr)
                    result = json.loads(tested.stdout)
                    self.assertTrue(result['valid'])
                    self.assertEqual(result['legacy_weight'],50 if version == 5 else 400)
                    print(json.dumps(result,sort_keys=True))

if __name__ == '__main__':
    unittest.main(verbosity=2)

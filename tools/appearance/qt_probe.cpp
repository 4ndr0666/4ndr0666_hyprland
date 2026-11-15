// Read-only, offscreen Qt Widgets appearance probe. No application event loop.
#include <QApplication>
#include <QFontInfo>
#include <QIcon>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QPalette>
#include <QPixmap>
#include <QPushButton>
#include <QStyle>
#include <QStyleFactory>
#include <cstdio>
int main(int argc, char **argv) {
    QApplication app(argc, argv);
    QJsonObject out;
    out["qt_version"] = QString::fromLatin1(qVersion());
    out["style"] = app.style()->objectName();
    out["available_styles"] = QJsonArray::fromStringList(QStyleFactory::keys());
    out["icon_theme"] = QIcon::themeName();
    out["icon_paths"] = QJsonArray::fromStringList(QIcon::themeSearchPaths());
    out["folder_icon_resolves"] = !QIcon::fromTheme(QStringLiteral("folder")).isNull();
    out["requested_font"] = app.font().family();
    out["resolved_font"] = QFontInfo(app.font()).family();
    out["point_size"] = app.font().pointSizeF();
    out["window_color"] = app.palette().color(QPalette::Window).name();
    out["text_color"] = app.palette().color(QPalette::WindowText).name();
    if (argc == 2) {
        QPushButton button(QStringLiteral("Noto Sans 9 — Colorful appearance"));
        button.resize(420, 96);
        QPixmap image(button.size());
        image.fill(Qt::transparent);
        button.render(&image);
        out["render_saved"] = image.save(QString::fromLocal8Bit(argv[1]), "PNG");
    }
    const QByteArray json = QJsonDocument(out).toJson(QJsonDocument::Compact);
    std::fwrite(json.constData(), 1, static_cast<size_t>(json.size()), stdout);
    std::fputc('\n', stdout);
    return 0;
}

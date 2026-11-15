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
#include <QProxyStyle>
#include <QSet>
#include <QStyle>
#include <QStyleFactory>
#include <cstdio>
// Follow actual QProxyStyle instances; never accept a wrapper name alone.
QJsonObject describeStyle(const QStyle *style) {
    QJsonObject out;
    QJsonArray chain;
    QSet<const QStyle *> seen;
    const QStyle *current = style;
    bool complete = false;
    for (int depth = 0; current && depth < 16 && !seen.contains(current); ++depth) {
        seen.insert(current);
        QJsonObject node;
        node["name"] = current->objectName();
        node["class"] = QString::fromLatin1(current->metaObject()->className());
        const auto *proxy = dynamic_cast<const QProxyStyle *>(current);
        node["proxy"] = proxy != nullptr;
        chain.append(node);
        if (!proxy) {
            complete = true;
            out["effective_style"] = current->objectName();
            break;
        }
        current = proxy->baseStyle();
    }
    out["style_chain"] = chain;
    out["style_chain_complete"] = complete;
    return out;
}

int main(int argc, char **argv) {
    QApplication app(argc, argv);
    QJsonObject out;
    out = describeStyle(app.style());
    out["qt_version"] = QString::fromLatin1(qVersion());
    out["style"] = app.style()->objectName();
    out["available_styles"] = QJsonArray::fromStringList(QStyleFactory::keys());
    out["icon_theme"] = QIcon::themeName();
    out["icon_paths"] = QJsonArray::fromStringList(QIcon::themeSearchPaths());
    out["folder_icon_resolves"] = !QIcon::fromTheme(QStringLiteral("folder")).isNull();
    out["requested_font"] = app.font().family();
    out["resolved_font"] = QFontInfo(app.font()).family();
    out["point_size"] = app.font().pointSizeF();
    out["font_weight"] = int(app.font().weight());
    out["resolved_font_weight"] = int(QFontInfo(app.font()).weight());
    out["font_serialized"] = app.font().toString();
    out["window_color"] = app.palette().color(QPalette::Window).name();
    out["text_color"] = app.palette().color(QPalette::WindowText).name();
    if (argc == 2 && out["style_chain_complete"].toBool()) {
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

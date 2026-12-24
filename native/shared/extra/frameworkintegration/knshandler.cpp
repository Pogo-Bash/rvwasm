/*
    KPackage's "kns://" dependency handler for the native nqs disk: the same job as frameworkintegration's kpackage-install-handlers/kns
    (SPDX-FileCopyrightText: 2016 Aleix Pol Gonzalez, 2021 Alexander Lohnau, SPDX-License-Identifier: LGPL-2.0-only OR LGPL-3.0-only OR
    LicenseRef-KDE-Accepted-LGPL, from which the question handling and the symlink workaround below are taken), but for any number of URLs in
    one process:   knshandler URL [URL...]
    A Global Theme names 25 dependencies; KPackage ran this program once per dependency, each time loading the providers and the categories again
    (about 3.5 s of the 7 s per dependency, through the page's relay). Here one engine per knsrc file loads its providers once, the entries are
    searched and installed MAX_PARALLEL at a time (NQ_KNS_PARALLEL), over the engines' own connections, and the exit status is 0 only if every
    URL is installed (or was already): the caller (nativeqt's KPackage patch, patches/nqshared-kpackage.diff) then runs a failed batch again one by
    one, so the dialog names the dependency that failed.
*/

#include <QCoreApplication>
#include <QDebug>
#include <QElapsedTimer>
#include <QFile>
#include <QFileInfo>
#include <QHash>
#include <QSet>
#include <QStandardPaths>
#include <QTimer>
#include <QUrl>
#include <QUrlQuery>

#include <KLocalizedString>
#include <KNotification>

#include <KNSCore/EngineBase>
#include <KNSCore/Question>
#include <KNSCore/QuestionManager>
#include <KNSCore/ResultsStream>
#include <KNSCore/Transaction>

#include <cstdio>

// BUG: 414570 (as upstream): the old window decoration registry name is a symlink to the new one.
static void createSymlinkForWindowDecorations()
{
    QFileInfo info(QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation) + QLatin1String("/knewstuff3/aurorae.knsregistry"));
    if (info.isSymbolicLink()) {
        return;
    }
    if (info.exists()) {
        QFile::remove(info.absoluteFilePath());
    }
    QFileInfo newFileInfo(QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation) + QLatin1String("/knewstuff3/window-decorations.knsregistry"));
    QFile file(newFileInfo.absoluteFilePath());
    if (!newFileInfo.exists()) {
        file.open(QFile::WriteOnly);
        file.close();
    }
    file.link(info.absoluteFilePath());
}

struct Job {
    QUrl url;
    QString knsname;
    QString providerid;
    QString entryid;
    int linkid = 1;
    KNSCore::EngineBase *engine = nullptr;
    bool entryFound = false;
    bool installing = false;
    bool done = false;
    bool ok = false;
    QTimer *timeout = nullptr;
};

class Batch : public QObject
{
public:
    explicit Batch(const QStringList &urls, int maxParallel)
        : m_max(maxParallel)
    {
        m_clock.start();
        for (const QString &u : urls) {
            auto *job = new Job;
            job->url = QUrl(u);
            m_jobs.append(job);
        }
    }

    void start()
    {
        const QStringList availableConfigFiles = KNSCore::EngineBase::availableConfigFiles();
        for (Job *job : std::as_const(m_jobs)) {
            const QUrl &url = job->url;
            if (!url.isValid() || url.scheme() != QLatin1String("kns")) {
                fail(job, QStringLiteral("not a kns:// URL"));
                continue;
            }
            auto it = std::find_if(availableConfigFiles.begin(), availableConfigFiles.end(), [&url](const QString &f) {
                return f.endsWith(QLatin1String("/") + url.host());
            });
            if (it == availableConfigFiles.end()) {
                fail(job, QStringLiteral("couldn't find knsrc file for ") + url.host());
                continue;
            }
            job->knsname = *it;
            const auto pathParts = url.path().split(QLatin1Char('/'), Qt::SkipEmptyParts);
            if (pathParts.size() != 2) {
                fail(job, QStringLiteral("wrong format in the url path"));
                continue;
            }
            job->providerid = pathParts.at(0);
            job->entryid = pathParts.at(1);
            if (url.hasQuery()) {
                QUrlQuery query(url);
                if (query.hasQueryItem(QStringLiteral("linkid"))) {
                    bool ok;
                    job->linkid = query.queryItemValue(QStringLiteral("linkid")).toInt(&ok);
                    if (!ok) {
                        fail(job, QStringLiteral("linkid is not an integer"));
                        continue;
                    }
                }
            }
            engineFor(job);
        }
        for (auto *engine : std::as_const(m_engines)) {
            const QString name = m_engineName.value(engine);
            if (!engine->init(name)) {
                for (Job *job : std::as_const(m_jobs)) {
                    if (job->engine == engine) {
                        fail(job, QStringLiteral("couldn't initialize ") + name);
                    }
                }
            }
        }
        finishIfDone();
    }

    bool allOk() const
    {
        for (Job *job : m_jobs) {
            if (!job->ok) {
                return false;
            }
        }
        return true;
    }

private:
    void engineFor(Job *job)
    {
        auto *&engine = m_engines[job->knsname];
        if (!engine) {
            engine = new KNSCore::EngineBase(this);
            m_engineName.insert(engine, job->knsname);
            connect(engine, &KNSCore::EngineBase::signalProvidersLoaded, this, [this, engine]() {
                for (Job *j : std::as_const(m_jobs)) {
                    if (j->engine == engine && !j->done) {
                        m_ready.append(j);
                    }
                }
                pump();
            });
            connect(engine, &KNSCore::EngineBase::signalErrorCode, this, [this, engine](KNSCore::ErrorCode::ErrorCode code, const QString &message, const QVariant &metadata) {
                std::fprintf(stderr, "kns error (%s): %d %s %s\n", qPrintable(m_engineName.value(engine)), int(code), qPrintable(message), qPrintable(metadata.toString()));
                for (Job *j : std::as_const(m_jobs)) {
                    if (j->engine == engine && !j->done && !j->timeout) {
                        // before its search started: the engine itself is the problem
                        fail(j, QStringLiteral("engine error: ") + message);
                    }
                }
            });
        }
        job->engine = engine;
    }

    // One job at a time per knsrc file (its engine installs into one directory and keeps one registry; several installs of one engine at once
    // lost files here), different knsrc files in parallel up to m_max.
    void pump()
    {
        for (;;) {
            if (m_running >= m_max) {
                break;
            }
            int pick = -1;
            for (int i = 0; i < m_ready.size(); ++i) {
                if (!m_busy.contains(m_ready.at(i)->engine)) {
                    pick = i;
                    break;
                }
            }
            if (pick < 0) {
                break;
            }
            startJob(m_ready.takeAt(pick));
        }
        finishIfDone();
    }

    void startJob(Job *job)
    {
        if (job->done) {
            return;
        }
        m_running++;
        m_busy.insert(job->engine);
        job->timeout = new QTimer(this);
        job->timeout->setSingleShot(true);
        connect(job->timeout, &QTimer::timeout, this, [this, job]() {
            fail(job, QStringLiteral("timed out"));
        });
        job->timeout->start(180000);
        KNSCore::SearchRequest request(KNSCore::SortMode::Newest, KNSCore::Filter::ExactEntryId, job->entryid, QStringList{}, 0);
        KNSCore::ResultsStream *results = job->engine->search(request);
        connect(results, &KNSCore::ResultsStream::entriesFound, this, [this, job](const KNSCore::Entry::List &list) {
            // (the engine hands over what the cache and the provider say, more than once, and this job's search may carry others' entries)
            if (job->done || job->installing) {
                return;
            }
            const auto matching = std::find_if(list.begin(), list.end(), [job](const KNSCore::Entry &e) {
                return e.uniqueId() == job->entryid;
            });
            if (matching == list.end()) {
                return;
            }
            job->entryFound = true;
            const auto entry = *matching;
            if (job->providerid != entry.providerId()) {
                fail(job, QStringLiteral("wrong provider ") + job->providerid + QStringLiteral(" instead of ") + entry.providerId());
            } else if (entry.status() == KNSCore::Entry::Downloadable) {
                job->installing = true;
                auto *transaction = KNSCore::Transaction::installLinkId(job->engine, entry, job->linkid);
                connect(transaction, &KNSCore::Transaction::signalErrorCode, this, [this, job](KNSCore::ErrorCode::ErrorCode code, const QString &message, const QVariant &) {
                    fail(job, QStringLiteral("install error %1: %2").arg(int(code)).arg(message));
                });
                connect(transaction, &KNSCore::Transaction::signalEntryEvent, this, [this, job](const KNSCore::Entry &e, KNSCore::Entry::EntryEvent event) {
                    if (e.uniqueId() == job->entryid && event == KNSCore::Entry::StatusChangedEvent && e.status() == KNSCore::Entry::Installed) {
                        succeed(job, QStringLiteral("installed"));
                    }
                });
            } else if (entry.status() == KNSCore::Entry::Installed || entry.status() == KNSCore::Entry::Updateable) {
                succeed(job, QStringLiteral("already installed"));
            } else {
                // installing/deleted/...: wait for the next report of the cache or the provider
            }
        });
        connect(results, &KNSCore::ResultsStream::finished, this, [this, job]() {
            if (!job->entryFound) {
                fail(job, QStringLiteral("entry with id ") + job->entryid + QStringLiteral(" could not be found"));
            }
        });
        results->fetch();
    }

    void succeed(Job *job, const QString &what)
    {
        if (job->done) {
            return;
        }
        job->ok = true;
        std::fprintf(stderr, "kns: %s %s (%lld ms)\n", qPrintable(what), qPrintable(job->url.toString()), static_cast<long long>(m_clock.elapsed()));
        end(job);
    }

    void fail(Job *job, const QString &why)
    {
        if (job->done) {
            return;
        }
        std::fprintf(stderr, "kns: FAILED %s: %s\n", qPrintable(job->url.toString()), qPrintable(why));
        end(job);
    }

    void end(Job *job)
    {
        job->done = true;
        if (job->timeout) {
            job->timeout->stop();
            m_running--;
            m_busy.remove(job->engine);
        }
        pump();
    }

    void finishIfDone()
    {
        for (Job *job : std::as_const(m_jobs)) {
            if (!job->done) {
                return;
            }
        }
        QCoreApplication::exit(allOk() ? 0 : 1);
    }

    QList<Job *> m_jobs;
    QHash<QString, KNSCore::EngineBase *> m_engines;
    QHash<KNSCore::EngineBase *, QString> m_engineName;
    QList<Job *> m_ready;
    QSet<KNSCore::EngineBase *> m_busy;
    int m_running = 0;
    int m_max;
    QElapsedTimer m_clock;
};

int main(int argc, char **argv)
{
    createSymlinkForWindowDecorations();
    QCoreApplication app(argc, argv);
    app.setApplicationName(QStringLiteral("kpackage-knshandler"));
    app.setApplicationVersion(QStringLiteral("6.13.0-nq"));
    app.setQuitLockEnabled(false);
    const QStringList urls = app.arguments().mid(1);
    if (urls.isEmpty()) {
        std::fprintf(stderr, "usage: knshandler kns://KNSRC/PROVIDER/ID [...]\n");
        return 2;
    }

    // Questions (a YesNo or a Continue/Cancel from an installation) are shown as notifications, as upstream; the others are discarded.
    QObject::connect(KNSCore::QuestionManager::instance(), &KNSCore::QuestionManager::askQuestion, &app, [](KNSCore::Question *question) {
        auto discardQuestion = [question]() {
            question->setResponse(KNSCore::Question::InvalidResponse);
        };
        switch (question->questionType()) {
        case KNSCore::Question::YesNoQuestion: {
            auto f = KNotification::event(KNotification::StandardEvent::Notification, question->title(), question->question());
            auto *yes = f->addAction(i18n("Yes"));
            QObject::connect(yes, &KNotificationAction::activated, question, [question] {
                question->setResponse(KNSCore::Question::YesResponse);
            });
            auto *no = f->addAction(i18n("No"));
            QObject::connect(no, &KNotificationAction::activated, question, [question] {
                question->setResponse(KNSCore::Question::NoResponse);
            });
            QObject::connect(f, &KNotification::closed, question, discardQuestion);
        } break;
        case KNSCore::Question::ContinueCancelQuestion: {
            auto f = KNotification::event(KNotification::StandardEvent::Notification, question->title(), question->question());
            auto *continueAction = f->addAction(i18n("Continue"));
            QObject::connect(continueAction, &KNotificationAction::activated, question, [question]() {
                question->setResponse(KNSCore::Question::ContinueResponse);
            });
            auto *cancelAction = f->addAction(i18n("Cancel"));
            QObject::connect(cancelAction, &KNotificationAction::activated, question, [question]() {
                question->setResponse(KNSCore::Question::CancelResponse);
            });
            QObject::connect(f, &KNotification::closed, question, discardQuestion);
        } break;
        case KNSCore::Question::InputTextQuestion:
        case KNSCore::Question::SelectFromListQuestion:
        case KNSCore::Question::PasswordQuestion:
            discardQuestion();
            break;
        }
    });

    const int parallel = qEnvironmentVariableIsSet("NQ_KNS_PARALLEL") ? qMax(1, qEnvironmentVariableIntValue("NQ_KNS_PARALLEL")) : 4;
    Batch batch(urls, parallel);
    QTimer::singleShot(0, &batch, [&batch]() {
        batch.start();
    });
    // the whole batch: ten minutes at most
    QTimer::singleShot(600000, &app, []() {
        std::fprintf(stderr, "kns: FAILED: the batch took more than 10 minutes\n");
        QCoreApplication::exit(1);
    });
    return app.exec();
}

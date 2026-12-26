use std::path::PathBuf;
use std::sync::{Arc, LazyLock, Mutex, PoisonError};

use ardia_ui::whats_new::{Notes, parse, since};

use super::platform;

const SEEN_DEFAULTS_KEY: &str = "ACUpdateChangesSeenBuild";
const FILE: &str = "ArdiaChanges.json";

type Slot = Mutex<Option<Arc<Notes>>>;

static WAITING: Slot = Mutex::new(None);
static AFTER_UPDATE: LazyLock<Slot> = LazyLock::new(|| {
    Mutex::new(
        missed(
            platform::default_string(SEEN_DEFAULTS_KEY).as_deref(),
            super::running_build().as_deref(),
            || std::fs::read_to_string(bundled()?).ok(),
        )
        .map(Arc::new),
    )
});

fn get(slot: &Slot) -> Option<Arc<Notes>> {
    slot.lock().unwrap_or_else(PoisonError::into_inner).clone()
}

fn set(slot: &Slot, notes: Option<Arc<Notes>>) {
    *slot.lock().unwrap_or_else(PoisonError::into_inner) = notes;
}

fn bundled() -> Option<PathBuf> {
    let program = std::env::current_exe().ok()?;
    Some(program.parent()?.parent()?.join("Resources").join(FILE))
}

fn number(build: Option<&str>) -> Option<u64> {
    build?.trim().parse().ok()
}

fn missed(
    seen: Option<&str>,
    running: Option<&str>,
    read: impl FnOnce() -> Option<String>,
) -> Option<Notes> {
    let running = number(running)?;
    let seen = number(seen).unwrap_or_else(|| running.saturating_sub(1));
    if seen >= running {
        return None;
    }
    since(&parse(&read()?), seen, running).filter(|notes| !notes.is_empty())
}

fn offered(source: &str, running: Option<&str>, build: &str) -> Option<Notes> {
    since(&parse(source), number(running)?, number(Some(build))?)
        .filter(|notes| !notes.is_empty())
}

pub fn note_offered(source: &str, build: &str) {
    let notes = offered(source, super::running_build().as_deref(), build);
    set(&WAITING, notes.map(Arc::new));
}

pub fn waiting_changes() -> Option<Arc<Notes>> {
    super::pending_update().and_then(|_| get(&WAITING))
}

pub fn changes_after_update() -> Option<Arc<Notes>> {
    get(&AFTER_UPDATE)
}

pub fn changes_seen() {
    set(&AFTER_UPDATE, None);
    if let Some(build) = super::running_build() {
        platform::set_default_string(SEEN_DEFAULTS_KEY, &build);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn source() -> Option<String> {
        Some(
            r#"{"builds":[
                {"build":"30","version":"C","changes":[{"title":"Third"}]},
                {"build":"20","version":"B","changes":[{"title":"Second"}]},
                {"build":"10","version":"A","changes":[{"title":"First"}]},
                {"build":"5","version":"0","changes":[]}]}"#
                .to_owned(),
        )
    }

    fn titles(notes: Option<Notes>) -> Vec<String> {
        notes
            .map(|notes| notes.changes.into_iter().map(|c| c.title).collect())
            .unwrap_or_default()
    }

    #[test]
    fn after_an_update_every_missed_version_is_told_once() {
        assert_eq!(titles(missed(Some("10"), Some("30"), source)), [
            "Third", "Second"
        ]);
        assert_eq!(titles(missed(Some("10"), Some("20"), source)), ["Second"]);
        assert_eq!(titles(missed(None, Some("30"), source)), ["Third"]);
    }

    #[test]
    fn once_seen_the_list_is_not_even_read() {
        let never = || unreachable!("the list was read");
        assert_eq!(missed(Some("30"), Some("30"), never), None);
        assert_eq!(missed(Some("40"), Some("30"), never), None);
        assert_eq!(missed(Some("10"), None, never), None);
    }

    #[test]
    fn a_missing_broken_or_empty_list_shows_nothing() {
        assert_eq!(missed(None, Some("30"), || None), None);
        assert_eq!(missed(None, Some("30"), || Some("{".into())), None);
        assert_eq!(missed(None, Some("5"), source), None);
    }

    #[test]
    fn a_waiting_update_lists_only_what_this_version_lacks() {
        let source = source().unwrap();
        assert_eq!(titles(offered(&source, Some("10"), "20")), ["Second"]);
        assert_eq!(offered(&source, Some("30"), "30"), None);
        assert_eq!(offered("", Some("10"), "20"), None);
    }
}

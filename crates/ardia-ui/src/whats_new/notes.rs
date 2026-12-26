use serde_json::Value;

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Kind {
    Yours,
    New,
    Faster,
    Fixed,
}

impl Kind {
    pub const ALL: [Kind; 4] = [Kind::Yours, Kind::New, Kind::Faster, Kind::Fixed];

    fn named(name: &str) -> Kind {
        match name {
            "yours" => Kind::Yours,
            "faster" => Kind::Faster,
            "fixed" => Kind::Fixed,
            _ => Kind::New,
        }
    }

    pub fn heading(self) -> &'static str {
        match self {
            Kind::Yours => "Your changes",
            Kind::New => "New",
            Kind::Faster => "Faster",
            Kind::Fixed => "Fixed",
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Change {
    pub kind: Kind,
    pub title: String,
    pub text: String,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Build {
    pub build: u64,
    pub version: String,
    pub at: i64,
    pub changes: Vec<Change>,
    pub more: usize,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Notes {
    pub version: String,
    pub at: i64,
    pub updates: usize,
    pub changes: Vec<Change>,
    pub more: usize,
}

fn text(value: &Value, key: &str) -> String {
    value
        .get(key)
        .and_then(Value::as_str)
        .unwrap_or_default()
        .trim()
        .to_owned()
}

fn change(value: &Value) -> Option<Change> {
    let title = text(value, "title");
    (!title.is_empty()).then(|| Change {
        kind: Kind::named(&text(value, "kind")),
        title,
        text: text(value, "text"),
    })
}

pub fn parse(source: &str) -> Vec<Build> {
    let Ok(doc) = serde_json::from_str::<Value>(source) else {
        return Vec::new();
    };
    let list = |value: &Value, key: &str| {
        value
            .get(key)
            .and_then(Value::as_array)
            .cloned()
            .unwrap_or_default()
    };
    list(&doc, "builds")
        .iter()
        .filter_map(|entry| {
            Some(Build {
                build: text(entry, "build").parse().ok()?,
                version: text(entry, "version"),
                at: entry.get("at").and_then(Value::as_i64).unwrap_or(0),
                changes: list(entry, "changes").iter().filter_map(change).collect(),
                more: entry
                    .get("more")
                    .and_then(Value::as_u64)
                    .and_then(|more| usize::try_from(more).ok())
                    .unwrap_or(0),
            })
        })
        .collect()
}

pub fn since(builds: &[Build], after: u64, upto: u64) -> Option<Notes> {
    let mut missed: Vec<&Build> = builds
        .iter()
        .filter(|entry| entry.build > after && entry.build <= upto)
        .collect();
    missed.sort_by_key(|entry| std::cmp::Reverse(entry.build));
    let newest = *missed.first()?;
    let mut changes: Vec<Change> = Vec::new();
    for change in missed.iter().flat_map(|entry| &entry.changes) {
        if !changes.iter().any(|known| known.title == change.title) {
            changes.push(change.clone());
        }
    }
    changes.sort_by_key(|change| change.kind);
    Some(Notes {
        version: newest.version.clone(),
        at: newest.at,
        updates: missed.len(),
        more: missed.iter().map(|entry| entry.more).sum(),
        changes,
    })
}

impl Notes {
    pub fn is_empty(&self) -> bool {
        self.changes.is_empty() && self.more == 0
    }

    pub fn shortened(&self, most: usize) -> (&[Change], usize) {
        let shown = self.changes.len().min(most);
        (
            &self.changes[..shown],
            self.more + self.changes.len() - shown,
        )
    }

    pub fn grouped(&self, most_fixes: usize) -> (Vec<(Kind, Vec<&Change>)>, usize) {
        let mut left_out = self.more;
        let groups = Kind::ALL
            .into_iter()
            .filter_map(|kind| {
                let mut group: Vec<&Change> = self
                    .changes
                    .iter()
                    .filter(|change| change.kind == kind)
                    .collect();
                if kind == Kind::Fixed && group.len() > most_fixes {
                    left_out += group.len() - most_fixes;
                    group.truncate(most_fixes);
                }
                (!group.is_empty()).then_some((kind, group))
            })
            .collect();
        (groups, left_out)
    }
}

pub fn plus_more(more: usize) -> Option<String> {
    match more {
        0 => None,
        1 => Some("Plus 1 more fix or improvement.".to_owned()),
        more => Some(format!("Plus {more} more fixes and improvements.")),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const SOURCE: &str = r#"{"tag":"x","builds":[
        {"build":"300","version":"C","at":30,"more":2,"changes":[
            {"kind":"fixed","title":"Fix 3","text":""},
            {"kind":"new","title":"New 3","text":"Why."}]},
        {"build":"200","version":"B","at":20,"more":1,"changes":[
            {"kind":"yours","title":"Mine 2","text":""},
            {"kind":"new","title":"New 3","text":"Older words."},
            {"kind":"odd","title":"New 2","text":""},
            {"title":""}]},
        {"build":"100","version":"A","at":10,"more":9,"changes":[
            {"kind":"new","title":"New 1","text":""}]},
        {"build":"broken"}]}"#;

    fn titles(notes: &Notes) -> Vec<&str> {
        notes.changes.iter().map(|c| c.title.as_str()).collect()
    }

    #[test]
    fn every_missed_update_is_added_up_with_the_biggest_changes_first() {
        let builds = parse(SOURCE);
        assert_eq!(builds.len(), 3);
        let notes = since(&builds, 100, 300).expect("two missed updates");
        assert_eq!(titles(&notes), ["Mine 2", "New 3", "New 2", "Fix 3"]);
        assert_eq!(notes.changes[1].text, "Why.");
        assert_eq!(
            (notes.version.as_str(), notes.at, notes.updates, notes.more),
            ("C", 30, 2, 3)
        );
        assert_eq!(
            titles(&since(&builds, 100, 200).unwrap()),
            ["Mine 2", "New 3", "New 2"]
        );
    }

    #[test]
    fn nothing_missed_or_unreadable_notes_show_nothing() {
        let builds = parse(SOURCE);
        assert_eq!(since(&builds, 300, 300), None);
        assert_eq!(since(&builds, 400, 300), None);
        for broken in ["", "{", "[]", r#"{"builds":7}"#, r#"{"builds":[{}]}"#] {
            assert!(parse(broken).is_empty(), "{broken}");
        }
    }

    #[test]
    fn long_lists_are_shortened_and_the_rest_is_counted() {
        let notes = since(&parse(SOURCE), 0, 300).unwrap();
        let (shown, more) = notes.shortened(2);
        assert_eq!((shown.len(), more), (2, 12 + 3));
        let (groups, more) = notes.grouped(0);
        assert_eq!(
            groups
                .iter()
                .map(|(k, g)| (*k, g.len()))
                .collect::<Vec<_>>(),
            [(Kind::Yours, 1), (Kind::New, 3)]
        );
        assert_eq!(more, 12 + 1);
        assert_eq!(plus_more(0), None);
        assert_eq!(
            plus_more(13).as_deref(),
            Some("Plus 13 more fixes and improvements.")
        );
    }
}

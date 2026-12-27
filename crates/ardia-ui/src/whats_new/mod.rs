mod card;
mod dialog;
mod notes;

pub use card::UpdateList;
pub use dialog::overlay;
pub use notes::{Build, Change, Kind, Notes, parse, since};

use ardia_state::{Action, NewTab, WindowId};
use ardia_theme::tokens::space;
use gpui::{
    FontWeight, HighlightStyle, IntoElement, ParentElement, Styled, StyledText, div, prelude::*,
};

use crate::host::UiHost;
use crate::look::Palette;
use crate::primitives::tokens::{line_height, type_size};
use crate::scale::px;

pub const EVERY_CHANGE: &str = "https://github.com/ardia-browser/ardia/releases";
const SEE_EVERY_CHANGE: &str = "See every change";

fn open_every_change(host: &dyn UiHost, window: &WindowId) {
    host.dispatch(Action::NewTab {
        window: window.clone(),
        tab: NewTab {
            url: Some(EVERY_CHANGE.to_owned()),
            ..NewTab::default()
        },
    });
}

fn told(change: &Change) -> String {
    if change.text.is_empty() {
        change.title.clone()
    } else {
        format!("{}\n{}", change.title, change.text)
    }
}

fn bullet(change: &Change, lines: Option<usize>, p: &Palette) -> impl IntoElement + use<> {
    let bold = HighlightStyle {
        color: Some(p.text),
        font_weight: Some(FontWeight::SEMIBOLD),
        ..HighlightStyle::default()
    };
    let line = told(change);
    let marker = div()
        .flex_none()
        .h(px(line_height::PROSE_SMALL))
        .flex()
        .items_center()
        .child(div().size(px(space::XS)).rounded_full().bg(p.text_tertiary));
    row(p).child(marker).child(
        div()
            .flex_1()
            .min_w_0()
            .whitespace_normal()
            .when_some(lines, |this, lines| this.line_clamp(lines).text_ellipsis())
            .child(StyledText::new(line).with_highlights([(0..change.title.len(), bold)])),
    )
}

fn bullet_note(text: String, p: &Palette) -> impl IntoElement + use<> {
    row(p)
        .child(div().flex_none().size(px(space::XS)))
        .child(div().flex_1().min_w_0().child(text))
}

fn row(p: &Palette) -> gpui::Div {
    div()
        .flex_none()
        .flex()
        .gap(px(space::M))
        .text_size(px(type_size::small()))
        .line_height(px(line_height::PROSE_SMALL))
        .text_color(p.text_secondary)
}

#[cfg(test)]
mod tests {
    use super::{Change, Kind, told};

    #[test]
    fn a_description_starts_under_its_title() {
        let change = |text: &str| Change {
            kind: Kind::Fixed,
            title: "Title.".into(),
            text: text.into(),
        };
        assert_eq!(told(&change("Why.")), "Title.\nWhy.");
        assert_eq!(told(&change("")), "Title.");
    }
}

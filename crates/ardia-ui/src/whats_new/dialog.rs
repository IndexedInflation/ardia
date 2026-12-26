use std::cell::RefCell;
use std::sync::Arc;

use ardia_state::WindowId;
use ardia_theme::tokens::space;
use gpui::{
    AnyElement, App, ElementId, IntoElement, ParentElement, ScrollHandle, Styled, Window, div,
    prelude::*,
};

use super::{Notes, SEE_EVERY_CHANGE, bullet, bullet_note, notes::plus_more, open_every_change};
use crate::primitives::controls::{ButtonKind, PushButton};
use crate::primitives::edge_fade::edge_fade;
use crate::primitives::icons::Icon;
use crate::primitives::presence::Presence;
use crate::primitives::sheets::{Dialog, dialog_actions, dialog_title};
use crate::primitives::tokens::SheetSize;
use crate::primitives::tokens::typography::TextRole;
use crate::scale::px;
use crate::sidebar::motion_clock;
use crate::window::chrome::Chrome;

const LIST_HEIGHT: f32 = 400.0;
const FADE: f32 = 24.0;
const MOST_FIXES: usize = 8;

thread_local! {
    static SHOWN_IN: RefCell<Option<WindowId>> = const { RefCell::new(None) };
}

#[derive(Default)]
struct Shown {
    presence: Presence<Arc<Notes>>,
    scroll: ScrollHandle,
}

fn takes(window: &WindowId, active: bool, open: impl Fn(&WindowId) -> bool) -> bool {
    SHOWN_IN.with_borrow_mut(|shown| {
        if active && !shown.as_ref().is_some_and(open) {
            *shown = Some(window.clone());
        }
        shown.as_ref() == Some(window)
    })
}

fn subtitle(notes: &Notes) -> String {
    match notes.updates {
        0 | 1 => format!("You're now on {}.", notes.version),
        updates => format!(
            "You're now on {}. Here's everything from the last {updates} updates.",
            notes.version
        ),
    }
}

pub fn overlay(c: &Chrome, window: &mut Window, cx: &mut App) -> Option<AnyElement> {
    let id = c.window.id.clone();
    let private = c.window.kind == ardia_state::windows::WindowKind::Incognito
        || c.window.profile_id.is_incognito();
    let wanted = c.host.whats_new().filter(|_| {
        !private
            && takes(&id, crate::window::looks_active_in(window, cx), |shown| {
                c.host.store().read(|s| s.windows.contains_key(shown))
            })
    });
    let shown = window.use_keyed_state(
        ElementId::Name(format!("whats-new:{}", id.as_str()).into()),
        cx,
        |_, _| Shown::default(),
    );
    let now = motion_clock::now();
    let still = motion_clock::still();
    let (present, moving, scroll) = shown.update(cx, |shown, _| {
        let present = shown.presence.update(wanted.as_ref(), now, still);
        (present, shown.presence.running(now), shown.scroll.clone())
    });
    if moving {
        window.request_animation_frame();
    }
    let present = present?;
    let notes = present.item;
    let p = c.p;
    let close = {
        let host = Arc::clone(c.host);
        move |window: &mut Window, _: &mut App| {
            host.whats_new_seen();
            window.refresh();
        }
    };
    let (groups, more) = notes.grouped(MOST_FIXES);
    let above = -crate::scale::points(scroll.offset().y);
    let below = crate::scale::points(scroll.max_offset().y) - above;
    let list = div()
        .id("whats-new-list")
        .debug_selector(|| "whats-new-list".into())
        .min_h_0()
        .max_h(px(LIST_HEIGHT))
        .overflow_y_scroll()
        .track_scroll(&scroll)
        .flex()
        .flex_col()
        .gap(px(space::XL))
        .children(groups.into_iter().map(|(kind, changes)| {
            div()
                .flex_none()
                .flex()
                .flex_col()
                .gap(px(space::M))
                .child(
                    TextRole::SupportingStrong
                        .apply(div())
                        .text_color(p.text)
                        .child(crate::i18n::t(kind.heading())),
                )
                .children(changes.into_iter().map(|change| bullet(change, None, p)))
        }))
        .children(plus_more(more).map(|line| bullet_note(line, p)));
    let open = {
        let (host, close) = (Arc::clone(c.host), close.clone());
        move |window: &mut Window, cx: &mut App| {
            close(window, cx);
            open_every_change(host.as_ref(), &id);
        }
    };
    let done = close.clone();
    Some(
        Dialog::sheet("whats-new", SheetSize::L, p)
            .selector("whats-new")
            .showing(present.showing)
            .on_dismiss(close.clone())
            .on_submit(close)
            .child(dialog_title(
                "Ardia is up to date",
                Some(subtitle(&notes).into()),
                None,
                p,
            ))
            .child(div().mt(px(space::XL)).min_h_0().flex().flex_col().child(
                edge_fade(list, above.clamp(0.0, FADE), below.clamp(0.0, FADE), 0.0).vertical(),
            ))
            .child(dialog_actions(
                Some(
                    PushButton::new("whats-new-all", SEE_EVERY_CHANGE, p)
                        .kind(ButtonKind::Link)
                        .icon(Icon::ArrowUpRight)
                        .on_click(move |_, window, cx| open(window, cx))
                        .into_any_element(),
                ),
                None,
                [PushButton::new("whats-new-done", "Done", p)
                    .selector("whats-new-done")
                    .kind(ButtonKind::Primary)
                    .on_click(move |_, window, cx| done(window, cx))
                    .into_any_element()],
                p,
            ))
            .into_any_element(),
    )
}

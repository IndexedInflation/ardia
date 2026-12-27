use std::sync::Arc;
use std::time::Duration;

use gpui::{Modifiers, MouseButton, TestAppContext, point, px};

use super::support::{Browser, settle};
use crate::host::{PendingUpdate, UiHost};
use crate::sidebar::motion_clock;
use crate::whats_new::{EVERY_CHANGE, Notes, parse, since};

fn notes() -> Arc<Notes> {
    let source = r#"{"builds":[
        {"build":"3","version":"0.2.54 Nightly 3","at":1,"more":40,"changes":[
            {"kind":"new","title":"A new thing.","text":"It does this and that for you."},
            {"kind":"fixed","title":"A fix.","text":""}]},
        {"build":"2","version":"0.2.54 Nightly 2","at":1,"more":0,"changes":[
            {"kind":"yours","title":"Your own change.","text":"Why it is there."}]}]}"#;
    Arc::new(since(&parse(source), 1, 3).expect("two updates"))
}

fn frames(browser: &Browser, cx: &mut TestAppContext) {
    for _ in 0..4 {
        motion_clock::advance(Duration::from_millis(200));
        cx.executor().advance_clock(Duration::from_millis(200));
        browser.redraw(cx);
    }
}

#[gpui::test]
fn hovering_the_round_button_shows_what_the_update_changes(cx: &mut TestAppContext) {
    let browser = Browser::open(cx);
    let tab = browser.new_tab(cx, "");
    browser.activate_tab(cx, &tab);
    settle(&browser, cx);
    browser
        .host
        .stage(|staged| staged.update_notes = Some(notes()));
    browser
        .host
        .set_pending_update(Some(PendingUpdate::ready("0.2.54 Nightly 3")));
    browser.redraw(cx);
    let button = browser.bounds(cx, "ntp-update").expect("the button");
    assert!(browser.bounds(cx, "update-card").is_none());
    let mut visual = browser.visual(cx);
    visual.simulate_mouse_move(button.center(), None, Modifiers::none());
    visual.executor().advance_clock(Duration::from_millis(1));
    visual.run_until_parked();
    let card = visual.debug_bounds("update-card").expect("the card");
    let window = visual.update(|window, _| window.viewport_size());
    assert!(card.left() >= px(0.) && card.right() <= window.width);
    assert!(card.top() >= px(0.) && card.bottom() <= button.top());
    let elsewhere = point(window.width * 0.8, window.height * 0.5);
    visual.simulate_mouse_down(card.center(), MouseButton::Left, Modifiers::none());
    visual.run_until_parked();
    assert!(visual.debug_bounds("update-card").is_some());
    visual.simulate_mouse_down(elsewhere, MouseButton::Left, Modifiers::none());
    visual.run_until_parked();
    assert!(
        visual.debug_bounds("update-card").is_none(),
        "a click elsewhere closes it"
    );
}

#[gpui::test]
fn the_changes_pop_up_once_after_an_update_and_close_for_good(cx: &mut TestAppContext) {
    motion_clock::step_by_hand();
    let browser = Browser::open(cx);
    settle(&browser, cx);
    assert!(browser.bounds(cx, "whats-new").is_none());
    browser
        .host
        .stage(|staged| staged.whats_new = Some(notes()));
    frames(&browser, cx);
    assert!(browser.bounds(cx, "whats-new").is_some());
    assert!(browser.bounds(cx, "whats-new-list").is_some());
    browser.click(cx, "whats-new-done");
    frames(&browser, cx);
    assert!(browser.bounds(cx, "whats-new").is_none());
    assert!(browser.host.whats_new().is_none());
}

#[gpui::test]
fn escape_closes_the_changes(cx: &mut TestAppContext) {
    motion_clock::step_by_hand();
    let browser = Browser::open(cx);
    settle(&browser, cx);
    browser
        .host
        .stage(|staged| staged.whats_new = Some(notes()));
    frames(&browser, cx);
    browser.keys(cx, "escape");
    frames(&browser, cx);
    assert!(browser.bounds(cx, "whats-new").is_none());
    assert!(EVERY_CHANGE.starts_with("https://"));
}

use gpui::{Bounds, Pixels, TestAppContext, px};

use super::support::{Browser, settle};
use crate::host::{PendingUpdate, UpdateCommand};
use crate::mock::HostCall;

const BUTTON: &str = "ntp-update";

fn new_tab(cx: &mut TestAppContext) -> Browser {
    let browser = Browser::open(cx);
    let tab = browser.new_tab(cx, "");
    browser.activate_tab(cx, &tab);
    settle(&browser, cx);
    assert!(browser.bounds(cx, "new-tab-page").is_some());
    browser
}

fn show(
    browser: &Browser,
    cx: &mut TestAppContext,
    update: Option<PendingUpdate>,
) -> Option<Bounds<Pixels>> {
    browser.host.set_pending_update(update);
    browser.redraw(cx);
    browser.bounds(cx, BUTTON)
}

fn installs(browser: &Browser) -> usize {
    browser
        .host
        .calls()
        .iter()
        .filter(|call| **call == HostCall::Update(UpdateCommand::Install))
        .count()
}

#[gpui::test]
fn the_new_tab_page_shows_a_round_update_button_bottom_left_only_while_an_update_waits(
    cx: &mut TestAppContext,
) {
    let browser = new_tab(cx);
    assert_eq!(show(&browser, cx, None), None);
    let button = show(&browser, cx, Some(PendingUpdate::ready("0.2.54"))).expect("the button");
    let page = browser.bounds(cx, "new-tab-page").expect("the page");
    let palette = browser.bounds(cx, "ntp-customize").expect("the palette");
    assert_eq!(button.size, gpui::size(px(32.0), px(32.0)));
    let left = button.origin.x - page.origin.x;
    let right = page.right() - palette.right();
    assert!((left - right).abs() < px(0.5), "{left:?} vs {right:?}");
    assert!((button.center().y - palette.center().y).abs() < px(0.5));
    assert_eq!(show(&browser, cx, None), None);
}

#[gpui::test]
fn a_click_installs_a_waiting_update_but_not_one_still_downloading(cx: &mut TestAppContext) {
    let browser = new_tab(cx);
    show(
        &browser,
        cx,
        Some(PendingUpdate::downloading("0.2.54", 42, Some(100))),
    )
    .expect("the button while downloading");
    assert!(browser.bounds(cx, "ntp-update-ring").is_some());
    browser.click(cx, BUTTON);
    assert_eq!(installs(&browser), 0);
    show(&browser, cx, Some(PendingUpdate::ready("0.2.54"))).expect("the button when ready");
    assert!(browser.bounds(cx, "ntp-update-ring").is_none());
    browser.click(cx, BUTTON);
    assert_eq!(installs(&browser), 1);
}

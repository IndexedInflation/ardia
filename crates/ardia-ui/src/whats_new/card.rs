use std::sync::Arc;

use ardia_state::WindowId;
use ardia_theme::layout::panel;
use ardia_theme::tokens::{popover_width, space};
use gpui::{
    Anchor, AnyElement, App, ElementId, IntoElement, MouseDownEvent, ParentElement, RenderOnce,
    Styled, Window, anchored, deferred, div, prelude::*,
};

use super::{Notes, SEE_EVERY_CHANGE, bullet, bullet_note, notes::plus_more, open_every_change};
use crate::host::UiHost;
use crate::look::Palette;
use crate::primitives::controls::{PagePanel, inset_popover};
use crate::primitives::icons::{Icon, icon};
use crate::primitives::list::ListRow;
use crate::primitives::tokens::typography::TextRole;
use crate::primitives::tokens::{line_height, type_size};
use crate::scale::px;

const MOST: usize = 7;
const FEWEST: usize = 2;
const LINES: usize = 3;
const AROUND: f32 = 260.0;
const CHANGE: f32 = 66.0;

#[derive(Clone, Copy, Default)]
struct Pointer {
    on_button: bool,
    on_gap: bool,
    on_list: bool,
    closed: bool,
}

impl Pointer {
    fn near(self) -> bool {
        self.on_button || self.on_gap || self.on_list
    }
}

#[derive(Clone, Copy)]
enum Part {
    Button,
    Gap,
    List,
}

/// The update button with its list of changes, which opens in one place above the button.
#[derive(IntoElement)]
pub struct UpdateList {
    pub button: AnyElement,
    pub notes: Arc<Notes>,
    pub host: Arc<dyn UiHost>,
    pub window: WindowId,
    pub p: Palette,
}

fn fitting(window_height: f32) -> usize {
    (((window_height - AROUND) / CHANGE).max(0.0) as usize).clamp(FEWEST, MOST)
}

fn heading(host: &dyn UiHost) -> &'static str {
    match host.pending_update() {
        Some(update) if update.in_progress() => "Downloading update",
        Some(update) if !update.downloaded => "Update available",
        _ => "Update ready to install",
    }
}

impl UpdateList {
    fn panel(&self, window_height: f32) -> PagePanel {
        // Solid, because a freshly opened see-through panel can show a pale edge.
        let p = &Palette {
            glass: false,
            ..self.p
        };
        let (shown, more) = self.notes.shortened(fitting(window_height));
        let when = crate::live::ago(
            self.notes.at.saturating_mul(1000),
            ardia_state::store::now_ms(),
        );
        let text = p.text;
        let (host, window) = (Arc::clone(&self.host), self.window.clone());
        inset_popover("update-card", p, popover_width::L)
            .debug_selector(|| "update-card".into())
            .pb(px(panel::ROW_INSET))
            .child(
                div()
                    .px(px(panel::INSET))
                    .pt(px(space::XXS))
                    .flex()
                    .flex_col()
                    .child(
                        TextRole::Title
                            .apply(div())
                            .line_height(px(line_height::title()))
                            .text_color(p.text)
                            .child(crate::i18n::t(heading(self.host.as_ref()))),
                    )
                    .child(
                        TextRole::Supporting
                            .apply(div())
                            .line_height(px(line_height::PROSE_SMALL))
                            .text_color(p.text_secondary)
                            .child(format!("{} · {when}", self.notes.version)),
                    ),
            )
            .child(
                div()
                    .px(px(panel::INSET))
                    .pt(px(space::L))
                    .pb(px(space::XS))
                    .flex()
                    .flex_col()
                    .gap(px(space::M))
                    .children(shown.iter().map(|change| bullet(change, Some(LINES), p)))
                    .children(plus_more(more).map(|line| bullet_note(line, p))),
            )
            .child(
                div().px(px(panel::ROW_INSET)).child(
                    ListRow::new("update-card-all", p)
                        .label(SEE_EVERY_CHANGE)
                        .group("update-card-all")
                        .panel_footer(true)
                        .on_click(move |_, _, _| open_every_change(host.as_ref(), &window))
                        .child(
                            div()
                                .flex_1()
                                .text_size(px(type_size::body()))
                                .text_color(p.text_secondary)
                                .group_hover("update-card-all", move |style| style.text_color(text))
                                .child(crate::i18n::t(SEE_EVERY_CHANGE)),
                        )
                        .child(icon(Icon::ArrowUpRight, panel::ICON_SIZE, p.text_tertiary)),
                ),
            )
    }
}

impl RenderOnce for UpdateList {
    fn render(self, window: &mut Window, cx: &mut App) -> impl IntoElement {
        let key = ElementId::Name(format!("update-list:{}", self.window.as_str()).into());
        let pointer = window.use_keyed_state(key, cx, |_, _| Pointer::default());
        let at = *pointer.read(cx);
        let height = crate::scale::points(window.viewport_size().height);
        let list = (at.near() && !at.closed).then(|| self.panel(height));
        let over = |part: Part| {
            let pointer = pointer.clone();
            move |hovered: &bool, _: &mut Window, cx: &mut App| {
                pointer.update(cx, |at, cx| {
                    match part {
                        Part::Button => at.on_button = *hovered,
                        Part::Gap => at.on_gap = *hovered,
                        Part::List => at.on_list = *hovered,
                    }
                    at.closed &= at.near();
                    cx.notify();
                });
            }
        };
        let close = {
            let pointer = pointer.clone();
            move |_: &MouseDownEvent, _: &mut Window, cx: &mut App| {
                pointer.update(cx, |at, cx| {
                    at.closed = true;
                    cx.notify();
                });
            }
        };
        div()
            .id("update-list-button")
            .size_full()
            .on_hover(over(Part::Button))
            .child(self.button)
            .children(list.map(|panel| {
                div().absolute().top_0().left_0().child(deferred(
                    anchored()
                        .anchor(Anchor::BottomLeft)
                        .snap_to_window_with_margin(px(space::M))
                        .child(
                            div()
                                // The panel hides what is under it, so it reports its own hovering.
                                .child(panel.on_hover(over(Part::List)).on_mouse_down_out(close))
                                // Lets the pointer cross from the button to the panel.
                                .child(
                                    div()
                                        .id("update-list-gap")
                                        .h(px(space::M))
                                        .on_hover(over(Part::Gap)),
                                ),
                        ),
                ))
            }))
    }
}

#[cfg(test)]
mod tests {
    use super::fitting;

    #[test]
    fn small_windows_list_fewer_changes() {
        assert_eq!(fitting(1200.0), 7);
        assert_eq!(fitting(560.0), 4);
        assert_eq!(fitting(100.0), 2);
    }
}

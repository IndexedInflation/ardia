use std::sync::Arc;

use ardia_state::WindowId;
use ardia_theme::layout::panel;
use ardia_theme::tokens::{popover_width, space};
use gpui::{
    AnyView, App, Context, IntoElement, ParentElement, Render, Styled, Window, div, prelude::*,
};

use super::{Notes, SEE_EVERY_CHANGE, bullet, bullet_note, notes::plus_more, open_every_change};
use crate::host::UiHost;
use crate::look::Palette;
use crate::primitives::controls::inset_popover;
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

struct UpdateCard {
    notes: Arc<Notes>,
    host: Arc<dyn UiHost>,
    window: WindowId,
    p: Palette,
    closed: bool,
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

impl Render for UpdateCard {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        if self.closed {
            return div();
        }
        let p = &self.p;
        let (shown, more) = self
            .notes
            .shortened(fitting(crate::scale::points(window.viewport_size().height)));
        let when = crate::live::ago(
            self.notes.at.saturating_mul(1000),
            ardia_state::store::now_ms(),
        );
        let text = p.text;
        let (host, window) = (Arc::clone(&self.host), self.window.clone());
        let panel = inset_popover("update-card", p, popover_width::L)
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
            );
        div().pb(px(space::XXL)).child(
            div()
                .on_mouse_down_out(cx.listener(|card, _, _, cx| {
                    card.closed = true;
                    cx.notify();
                }))
                .child(panel),
        )
    }
}

pub fn card(
    notes: Arc<Notes>,
    host: Arc<dyn UiHost>,
    window: WindowId,
    p: &Palette,
) -> impl Fn(&mut Window, &mut App) -> AnyView + 'static {
    let p = *p;
    move |_, cx| {
        let (notes, host, window) = (Arc::clone(&notes), Arc::clone(&host), window.clone());
        cx.new(|_| UpdateCard {
            notes,
            host,
            window,
            p,
            closed: false,
        })
        .into()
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

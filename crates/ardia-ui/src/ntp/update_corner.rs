use gpui::{
    AnyElement, Hsla, IntoElement, MouseButton, ParentElement, Styled, div, prelude::*, svg,
};

use super::personalize::{BUTTON as PALETTE, GLYPH_DROP, INSET};
use crate::host::{PendingUpdate, UpdateCommand};
use crate::primitives::controls::{IconButton, tooltip};
use crate::scale::px;
use crate::sidebar::update_button::{pending, tip};
use crate::window::chrome::Chrome;

pub const SIDE: f32 = 32.0;
pub const GLYPH: f32 = 16.0;
const RING_RADIUS: f32 = 14.0;
const RING_WIDTH: f32 = 1.5;
const TRACK_OPACITY: f32 = 0.22;
const LUCIDE: &str = "xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"#000\" stroke-width=\"2\" stroke-linecap=\"round\" stroke-linejoin=\"round\"";
const CIRCLE_ARROW_UP: &str =
    "<circle cx=\"12\" cy=\"12\" r=\"10\"/><path d=\"m16 12-4-4-4 4\"/><path d=\"M12 16V8\"/>";
const DOWNLOAD: &str = "<path d=\"M12 15V3\"/><path d=\"M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4\"/><path d=\"m7 10 5 5 5-5\"/>";

fn glyph(shape: &str, color: Hsla) -> impl IntoElement {
    svg()
        .data(format!("<svg {LUCIDE}>{shape}</svg>").as_bytes())
        .size(px(GLYPH))
        .flex_none()
        .text_color(color)
}

fn ring_svg(progress: f32) -> String {
    let around = std::f32::consts::TAU * RING_RADIUS;
    let filled = around * (progress.clamp(0.0, 1.0) * 100.0).round() / 100.0;
    format!(
        "<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 32 32\" fill=\"none\" stroke=\"#000\" stroke-width=\"{RING_WIDTH}\" stroke-linecap=\"round\"><circle cx=\"16\" cy=\"16\" r=\"{RING_RADIUS}\" stroke-dasharray=\"{filled:.2} {around:.2}\" transform=\"rotate(-90 16 16)\"/></svg>"
    )
}

fn ring(update: &PendingUpdate, color: Hsla) -> impl IntoElement {
    let layer = |image: String, color: Hsla| {
        svg()
            .data(image.as_bytes())
            .absolute()
            .inset_0()
            .size(px(SIDE))
            .text_color(color)
    };
    let progress = update.progress().unwrap_or(0.0);
    div()
        .debug_selector(|| "ntp-update-ring".into())
        .absolute()
        .inset_0()
        .child(layer(ring_svg(1.0), color.opacity(TRACK_OPACITY)))
        .when(progress > 0.0, |this| {
            this.child(layer(ring_svg(progress), color))
        })
}

pub fn update_corner(c: &Chrome) -> Option<AnyElement> {
    let update = pending(c)?;
    let busy = update.in_progress();
    let host = c.host.clone();
    let rest = c.p.control;
    let notes = c.host.update_notes();
    let button = IconButton::toolbar_surface_on(
        div(),
        "ntp-update",
        tip(&update),
        SIDE,
        ardia_theme::tokens::capsule(SIDE),
        false,
        if busy {
            (rest, rest)
        } else {
            (c.p.control_hover, c.p.control_pressed)
        },
    )
    .debug_selector(|| "ntp-update".into())
    .bg(rest)
    .on_mouse_down(MouseButton::Left, |_, _, cx| cx.stop_propagation())
    .on_click(move |_, _, cx| {
        cx.stop_propagation();
        if !busy {
            host.update_command(UpdateCommand::Install);
        }
    })
    .when(!busy, |this| this.cursor_pointer())
    .when(notes.is_none(), |this| {
        this.tooltip(tooltip(tip(&update).into(), c.p))
    })
    .when(busy, |this| this.child(ring(&update, c.p.text)))
    .child(glyph(
        if busy { DOWNLOAD } else { CIRCLE_ARROW_UP },
        c.p.text,
    ));
    let button = button.into_any_element();
    let inside = match notes {
        Some(notes) => crate::whats_new::UpdateList {
            button,
            notes,
            host: c.host.clone(),
            window: c.window.id.clone(),
            p: *c.p,
        }
        .into_any_element(),
        None => button,
    };
    Some(
        div()
            .absolute()
            .left(px(INSET))
            .bottom(px(INSET - GLYPH_DROP + (PALETTE - SIDE) / 2.0))
            .size(px(SIDE))
            .child(inside)
            .into_any_element(),
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_ring_fills_from_empty_to_a_full_circle() {
        assert!(ring_svg(0.0).contains("stroke-dasharray=\"0.00 87.96\""));
        assert!(ring_svg(0.5).contains("stroke-dasharray=\"43.98 87.96\""));
        assert!(ring_svg(7.0).contains("stroke-dasharray=\"87.96 87.96\""));
    }
}

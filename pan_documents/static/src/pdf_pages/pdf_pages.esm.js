// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// Split, merge, turn and leave out pages. Nothing changes until Save, and the
// server makes the files.

import {Component, onWillDestroy, onWillStart, useState} from "@odoo/owl";
import {Dialog} from "@web/core/dialog/dialog";
import {_t} from "@web/core/l10n/translation";
import {loadPDFJSAssets} from "@web/core/utils/pdfjs";
import {useService} from "@web/core/utils/hooks";

const PREVIEWS = 200;

export class PanPdfPages extends Component {
    static template = "pan_documents.PdfPages";
    static components = {Dialog};
    static props = {ids: Array, onDone: Function, close: Function};

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.state = useState({
            pages: [],
            files: [],
            names: {},
            every: 2,
            originals: "keep",
            busy: false,
        });
        this.dragged = null;
        this.gone = false;
        onWillDestroy(() => {
            this.gone = true;
        });
        onWillStart(async () => {
            const files = await this.orm.call("dms.file", "pan_pdf_info", [
                this.props.ids,
            ]);
            this.state.files = files;
            for (const file of files) {
                for (let page = 0; page < file.pages; page++) {
                    this.state.pages.push({
                        key: `${file.id}-${page}`,
                        fileId: file.id,
                        page,
                        turn: 0,
                        cut: false,
                        image: false,
                    });
                }
            }
            this.preview();
        });
    }

    get title() {
        return this.state.files.length > 1 ? _t("Merge PDF") : _t("Split PDF");
    }

    // The new files: the pages between two cuts.
    get groups() {
        const groups = [];
        let pages = [];
        for (const page of this.state.pages) {
            pages.push(page);
            if (page.cut) {
                groups.push(pages);
                pages = [];
            }
        }
        if (pages.length) {
            groups.push(pages);
        }
        return groups.map((inside, index) => ({
            key: inside[0].key,
            pages: inside,
            name: this.state.names[inside[0].key] ?? this.nameOf(inside, index, groups),
        }));
    }

    nameOf(pages, index, groups) {
        const file = this.state.files.find((one) => one.id === pages[0].fileId);
        return groups.length > 1 ? `${file.stem} ${index + 1}` : file.stem;
    }

    // Small pictures, one by one; without one a page has its number.
    async preview() {
        try {
            await loadPDFJSAssets();
            const documents = {};
            for (const page of this.state.pages.slice(0, PREVIEWS)) {
                documents[page.fileId] ||= await globalThis.pdfjsLib.getDocument(
                    `/web/content/dms.file/${page.fileId}/content`
                ).promise;
                const source = await documents[page.fileId].getPage(page.page + 1);
                const width = source.getViewport({scale: 1}).width;
                const viewport = source.getViewport({scale: 220 / width});
                const canvas = document.createElement("canvas");
                canvas.width = viewport.width;
                canvas.height = viewport.height;
                await source.render({
                    canvasContext: canvas.getContext("2d"),
                    viewport,
                }).promise;
                if (this.gone) {
                    break;
                }
                page.image = canvas.toDataURL("image/jpeg", 0.8);
            }
            Object.values(documents).forEach((one) => one.destroy());
        } catch (error) {
            console.warn("No preview of these pages", error);
        }
    }

    onTurn(page) {
        page.turn = (page.turn + 90) % 360;
    }

    onRemove(page) {
        const index = this.state.pages.indexOf(page);
        if (page.cut && index && !this.state.pages[index - 1].cut) {
            this.state.pages[index - 1].cut = true;
        }
        this.state.pages.splice(index, 1);
    }

    onMove(page, step) {
        const index = this.state.pages.indexOf(page);
        this.moveTo(index, index + step);
    }

    // The cuts stay where they are: the page goes, not the end of the file.
    moveTo(from, to) {
        const pages = this.state.pages;
        if (from < 0 || to < 0 || to >= pages.length || from === to) {
            return;
        }
        const cuts = pages.map((page) => page.cut);
        const [page] = pages.splice(from, 1);
        pages.splice(to, 0, page);
        pages.forEach((one, index) => {
            one.cut = cuts[index];
        });
    }

    onDrop(page) {
        const pages = this.state.pages;
        this.moveTo(pages.indexOf(this.dragged), pages.indexOf(page));
        this.dragged = null;
    }

    // Order of whole files, for merging.
    onMoveFile(index, step) {
        const files = this.state.files;
        const [file] = files.splice(index, 1);
        files.splice(index + step, 0, file);
        const order = files.map((one) => one.id);
        this.state.pages.forEach((page) => {
            page.cut = false;
        });
        this.state.pages.sort(
            (a, b) => order.indexOf(a.fileId) - order.indexOf(b.fileId)
        );
    }

    cutEvery(number) {
        const last = this.state.pages.length - 1;
        this.state.pages.forEach((page, index) => {
            page.cut = number > 0 && index < last && (index + 1) % number === 0;
        });
    }

    onCutEvery() {
        this.cutEvery(Math.max(1, Math.floor(this.state.every) || 1));
    }

    onCutFiles() {
        this.state.pages.forEach((page, index) => {
            const next = this.state.pages[index + 1];
            page.cut = Boolean(next) && next.fileId !== page.fileId;
        });
    }

    async onSave() {
        this.state.busy = true;
        try {
            const plan = this.groups.map((group) => ({
                name: group.name,
                pages: group.pages.map((page) => [page.fileId, page.page, page.turn]),
            }));
            const made = await this.orm.call("dms.file", "pan_pdf_make", [
                this.props.ids,
                plan,
                this.state.originals,
            ]);
            this.notification.add(_t("%s files made.", made.length), {type: "success"});
            this.props.close();
            await this.props.onDone();
        } finally {
            this.state.busy = false;
        }
    }
}
